# vim:ts=8:sw=8:tw=0:noet

"""Check Directory contact fields, email syntax, and optional reachability."""

import re
import logging as log
import os
import ipaddress
import socket
from time import monotonic, time
from email.utils import parseaddr

# this is ugly and only for assertive programming
import __main__ 

from yapsy.IPlugin import IPlugin
from diskcache import Cache

try:
	import dns.resolver as mx_resolver
	from dns.exception import DNSException
except ImportError:
	mx_resolver = None
	DNSException = OSError  # No DNS library exceptions can occur in local-only mode.

from customwarnings import DataCheckWarningLevel, DataCheckWarning, DataCheckEntityType, make_check_id
from nncontacts import NNContacts
from public_endpoint import is_public_unicast

PLACEHOLDER_EMAIL_DOMAINS = frozenset({"example.org", "test.com"})
GENERIC_EMAIL_SUFFIXES = frozenset(
    {
        "com",
        "org",
        "net",
        "edu",
        "gov",
        "mil",
        "int",
        "info",
        "biz",
        "name",
        "pro",
        "eu",
    }
)

# Machine-readable check documentation for the manual generator and other tooling.
# Keep severity/entity/fields aligned with the emitted DataCheckWarning(...) calls.
CHECK_DOCS = {'CTF:EmailMissing': {'entity': 'CONTACT',
                                                   'fields': ['email'],
                                                   'severity': 'ERROR',
                                                   'summary': 'Missing email for '
                                                              "contact ('email' "
                                                              'attribute is empty)'},
 'CTF:EmailInvalid': {'entity': 'CONTACT',
                                              'fields': ['email'],
                                              'severity': 'WARNING',
                                              'summary': 'Email for contact is invalid '
                                                         "- offending  'email' "
                                                         'attribute value: '},
 'CTF:EmailUnreachable': {'entity': 'CONTACT',
                                                'fields': ['email'],
                                                'severity': 'WARNING',
                                                'summary': 'Contact email domain has no usable DNS MX record'},
 'CTF:EmailSmtpUnconfirmed': {'entity': 'CONTACT', 'fields': ['email'], 'severity': 'INFO',
                              'summary': 'The domain has mail servers, but QC could not confirm an SMTP greeting.',
                              'fix': 'Check whether the QC host permits outbound TCP port 25 before asking the contact to verify the address.'},
 'CTF:EmailPlaceholder': {'entity': 'CONTACT',
                                                'fields': ['email'],
                                                'fix': 'Replace the placeholder email '
                                                       'address with a real working '
                                                       'contact email address for the '
                                                       'person or organisation.',
                                                'severity': 'ERROR',
                                                'summary': 'The contact email uses a '
                                                           'placeholder domain such '
                                                           'as example.org, test.com, or '
                                                           'unknown.<suffix> and is '
                                                           'not a real operational '
                                                           'email address.'},
 'CTF:EmailCountrySuffix': {'entity': 'CONTACT',
                                                  'fields': ['CONTACT.email', 'BIOBANK.country'],
                                                  'fix': 'Verify that the email '
                                                         'belongs to the correct '
                                                         'institution. If the email '
                                                         'domain uses a country-code '
                                                         'suffix that does not match '
                                                         'the linked biobank country, '
                                                         'replace it with the correct '
                                                         'institutional email or '
                                                         'confirm that the cross-border '
                                                         'assignment is intentional.',
                                                  'severity': 'WARNING',
                                                  'summary': 'The contact email uses a '
                                                             'country-code domain '
                                                             'suffix that does not '
                                                             'match the linked '
                                                             'biobank country. Generic '
                                                             'domains and non-country '
                                                             'staging areas such as '
                                                             'EU and EXT are '
                                                             'excluded.'},
 'CTF:FirstNameMissing': {'entity': 'CONTACT',
                                             'fields': ['first_name'],
                                             'severity': 'WARNING',
                                             'summary': 'Missing first name for '
                                                        "contact ('first_name' "
                                                        'attribute is empty)'},
 'CTF:LastNameMissing': {'entity': 'CONTACT',
                                                    'fields': ['last_name'],
                                                    'severity': 'WARNING',
                                                    'summary': 'Missing last name for '
                                                               "contact ('last_name' "
                                                               'attribute is empty)'},
 'CTF:PhoneMissing': {'entity': 'CONTACT',
                                                   'fields': ['phone'],
                                                   'severity': 'WARNING',
                                                   'summary': 'Missing phone for '
                                                              "contact ('phone' "
                                                              "attribute is empty'"},
 'CTF:PhoneInvalid': {'entity': 'CONTACT',
                                                  'fields': ['phone'],
                                                  'severity': 'ERROR',
                                                  'summary': 'Phone number for contact '
                                                             'does not conform to the '
                                                             'E.123 international '
                                                             'standard (means starts '
                                                             'with + sign, no spaces) '
                                                             '- offending phone number '
                                                             "in 'phone' attribute: "}}


def get_email_domain(email: str) -> str:
    """Extract and normalize the domain from a syntactically split email address.

    Args:
        email: Candidate email string; non-strings and values without ``@`` are rejected.

    Returns:
        The stripped lowercase domain, or an empty string for unsupported input.
    """
    if not isinstance(email, str) or "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].strip().lower()


def is_placeholder_email_domain(domain: str) -> bool:
    """Return whether an email domain is reserved, illustrative, or obviously fake.

    Args:
        domain: Normalized domain to compare with known placeholder domains and suffixes.

    Returns:
        ``True`` for configured placeholder domains or suffixes; otherwise ``False``.
    """
    if not domain:
        return False
    if domain in PLACEHOLDER_EMAIL_DOMAINS:
        return True
    return domain.startswith("unknown.")


def is_email_syntax_valid(email: str) -> bool:
    """Apply the plugin's conservative local syntax rules to one email address.

    Args:
        email: Candidate email value checked without DNS or network access.

    Returns:
        ``True`` when the value has one usable local part and a plausible domain; otherwise ``False``.
    """
    if not isinstance(email, str):
        return False
    normalized = email.strip()
    if not normalized or "@" not in normalized:
        return False
    parsed_name, parsed_email = parseaddr(normalized)
    if parsed_name:
        return False
    if parsed_email != normalized:
        return False
    local_part, domain = normalized.rsplit("@", 1)
    if not local_part or not domain:
        return False
    if domain.startswith(".") or domain.endswith(".") or "." not in domain:
        return False
    if ".." in normalized:
        return False
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized))


def get_email_country_suffix(email: str) -> str:
    """Extract a plausible two-letter country suffix from an email domain.

    Args:
        email: Candidate email string from which the final domain label is inspected.

    Returns:
        The uppercase two-letter suffix, or an empty string when none is inferable.
    """
    domain = get_email_domain(email)
    if not domain or "." not in domain:
        return ""
    suffix = domain.rsplit(".", 1)[1].upper()
    if suffix.lower() in GENERIC_EMAIL_SUFFIXES:
        return ""
    if not NNContacts.is_iso_country_code(suffix):
        return ""
    return suffix


def get_contact_biobank_contexts(dir, contact: dict) -> list[tuple[str, str]]:
    """Resolve unique country-bearing biobank contexts linked to a contact.

    Args:
        dir: Loaded Directory view used for direct and collection-mediated biobank relationships.
        contact: Contact record whose owner and usage relationships are traversed.

    Returns:
        Sorted unique ``(biobank_id, country_code)`` pairs; unresolved relationships are omitted.
    """
    contexts: list[tuple[str, str]] = []
    seen_biobanks = set()

    for biobank_ref in contact.get("biobanks", []):
        biobank_id = biobank_ref.get("id")
        if biobank_id:
            seen_biobanks.add(biobank_id)

    for collection_ref in contact.get("collections", []):
        collection_id = collection_ref.get("id")
        if not collection_id:
            continue
        try:
            biobank_id = dir.getCollectionBiobankId(collection_id)
        except Exception:
            continue
        if biobank_id:
            seen_biobanks.add(biobank_id)

    for biobank_id in sorted(seen_biobanks):
        biobank = dir.getBiobankById(biobank_id)
        if not biobank:
            continue
        country_value = biobank.get("country")
        if isinstance(country_value, dict):
            country_value = country_value.get("id") or country_value.get("name")
        country = NNContacts.normalize_code(country_value)
        staging_area = NNContacts.extract_staging_area(biobank.get("id"))
        if not country:
            continue
        if NNContacts.is_non_member_staging_area(staging_area, country=country):
            continue
        contexts.append((biobank_id, country))

    return contexts


def build_country_suffix_warning(contact: dict, contexts: list[tuple[str, str]]) -> str:
    """Describe a mismatch between a contact email suffix and linked biobank countries.

    Args:
        contact: Contact record supplying identifier and email evidence.
        contexts: Resolved ``(biobank_id, country_code)`` contexts that disagree with the suffix.

    Returns:
        A deterministic reviewer-facing mismatch message naming the suffix and affected biobanks.
    """
    suffix = get_email_country_suffix(contact["email"])
    countries = sorted({country for _, country in contexts})
    biobank_ids = sorted({biobank_id for biobank_id, _ in contexts})
    countries_text = ", ".join(countries)
    biobanks_text = ", ".join(biobank_ids)
    return (
        f"Email for contact uses country-code domain suffix '.{suffix.lower()}', "
        f"but the linked biobank country is {countries_text} "
        f"(linked biobank IDs: {biobanks_text})"
    )

def _read_smtp_greeting(ip, deadline):
    """Connect to a pinned numeric address and read a bounded SMTP 220 greeting.

    Args:
        ip: Validated public IPv4 or IPv6 mail exchanger address.
        deadline: Absolute monotonic time by which this attempt must finish.

    Returns:
        True for a complete service-ready greeting; False for EOF or a different reply.

    Raises:
        OSError: The connection failed, timed out or exhausted the time budget.
    """
    with socket.socket(socket.AF_INET if ip.version == 4 else socket.AF_INET6, socket.SOCK_STREAM) as client:
        client.settimeout(_remaining(deadline))
        client.connect((str(ip), 25))
        pending = b""
        size = 0
        while size < 2048:
            client.settimeout(_remaining(deadline))
            chunk = client.recv(min(512, 2048 - size))
            if not chunk:
                break
            size += len(chunk)
            pending += chunk
            while b"\r\n" in pending:
                line, pending = pending.split(b"\r\n", 1)
                if line == b"220" or line.startswith(b"220 "):
                    return True
                if not line.startswith(b"220-"):
                    return False
    return False


def _remaining(deadline):
    """Return a positive timeout within the current attempt's wall-clock budget.

    Args:
        deadline: Absolute monotonic deadline for the operation.

    Returns:
        Remaining seconds, capped at three seconds for each blocking operation.

    Raises:
        TimeoutError: The deadline has already passed.
    """
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("Mail server check deadline reached")
    return min(3.0, remaining)


def smtp_greeting_available(exchanges):
    """Look for a service-ready greeting on public MX endpoints without sending data.

    Args:
        exchanges: MX hostnames from a successful DNS check, ordered by preference.

    Returns:
        True if a server greeted the checker; False means unconfirmed, not an
        invalid mailbox. No more than five hosts and eight IPs per host are tried.
    """
    deadline = monotonic() + 15
    for host in exchanges[:5]:
        if monotonic() >= deadline:
            break
        try:
            addresses = []
            for kind in ("A", "AAAA"):
                records = mx_resolver.resolve(host, kind, search=False, raise_on_no_answer=False,
                                              lifetime=_remaining(deadline))
                addresses.extend(ipaddress.ip_address(record.address) for record in records)
            if not addresses or not all(map(is_public_unicast, addresses)):
                continue
        except (DNSException, OSError, ValueError):
            continue
        for ip in list(dict.fromkeys(addresses))[:8]:
            try:
                if _read_smtp_greeting(ip, min(deadline, monotonic() + 3)):
                    return True
            except OSError:
                continue
    return False


class ContactFields(IPlugin):
	"""Validate contact names, email syntax, domains, and country consistency.

	The plugin performs local checks, cached MX lookups, and opt-in SMTP greeting checks. It never tests a mailbox or sends mail.
	"""
	CHECK_ID_PREFIX = "CTF"
	def check(self, dir, args):
		"""Inspect visible contacts and return field, syntax, domain, and country-suffix warnings.

		Args:
		    dir: Loaded Directory view providing contacts, linked biobanks, countries, and National Node identifiers.
		    args: Remote-check and cache controls. check_email_smtp requests an SMTP greeting only after a successful MX lookup.

		Returns:
		    CTF warnings for missing, placeholder, malformed, unresolved, or country-inconsistent contact fields.
		"""
		warnings = []
		log.info("Running contact fields checks (ContactFields)")
		ValidateEmails = True
		assert 'emails' in __main__.remoteCheckList
		if 'emails' in args.disableChecksRemote:
			ValidateEmails = False
		else:
			ValidateEmails = True
		if ValidateEmails and mx_resolver is None:
			log.warning(
				"dnspython is not installed; skipping MX queries while keeping local email checks enabled."
			)
			ValidateEmails = False

		cache_dir = 'data-check-cache/emails'
		if not os.path.exists(cache_dir):
			os.makedirs(cache_dir)
		cache = Cache(cache_dir)
		if 'emails' in args.purgeCaches:
			cache.clear()
			
		for contact in dir.getContacts():
			if(not 'first_name' in contact or re.search(r'^\s*$', contact['first_name'])):
				warnings.append(DataCheckWarning(make_check_id(self, "FirstNameMissing"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Missing first name for contact ('first_name' attribute is empty)"))
			if(not 'last_name' in contact or re.search(r'^\s*$', contact['last_name'])):
				warnings.append(DataCheckWarning(make_check_id(self, "LastNameMissing"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Missing last name for contact ('last_name' attribute is empty)"))
			if(not 'email' in contact or re.search(r'^\s*$', contact['email'])):
				warnings.append(DataCheckWarning(make_check_id(self, "EmailMissing"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.ERROR, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Missing email for contact ('email' attribute is empty)"))
			elif(not is_email_syntax_valid(contact['email'])):
				warnings.append(DataCheckWarning(make_check_id(self, "EmailInvalid"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Email for contact is invalid - offending  'email' attribute value: " + contact['email']))
			else:
				email_domain = get_email_domain(contact['email'])
				placeholder_email = is_placeholder_email_domain(email_domain)
				if placeholder_email:
					warnings.append(DataCheckWarning(make_check_id(self, "EmailPlaceholder"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.ERROR, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Email for contact uses a placeholder domain and must be replaced - offending 'email' attribute value: " + contact['email']))

				email_country_suffix = get_email_country_suffix(contact['email'])
				if email_country_suffix:
					contexts = get_contact_biobank_contexts(dir, contact)
					if contexts and email_country_suffix not in {country for _, country in contexts}:
						warnings.append(DataCheckWarning(make_check_id(self, "EmailCountrySuffix"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', build_country_suffix_warning(contact, contexts)))

				if ValidateEmails and not placeholder_email:
					key = "dns-mx-hosts-v2:" + email_domain
					try:
						hosts = cache.get(key)
						if hosts is None:
							try:
								answers = mx_resolver.resolve(email_domain, "MX", lifetime=5, search=False)
								ttl = min(3600, getattr(answers, "expiration", 0) - time())
								ordered = sorted((answer.preference, str(answer.exchange).lower())
								                 for answer in answers if str(answer.exchange) != ".")
								hosts = tuple(dict.fromkeys(host for _, host in ordered))
							except (mx_resolver.NXDOMAIN, mx_resolver.NoAnswer):
								hosts = ()
								ttl = 300
							if ttl > 0:
								cache.set(key, hosts, expire=ttl)
						if not hosts:
							warnings.append(DataCheckWarning(make_check_id(self, "EmailUnreachable"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Contact email domain has no usable DNS MX record"))
						elif getattr(args, "check_email_smtp", False):
							smtp_key = ("smtp-greeting-v1", email_domain, hosts)
							ready = cache.get(smtp_key)
							if ready is None:
								ready = smtp_greeting_available(hosts)
								cache.set(smtp_key, ready, expire=3600 if ready else 600)
							if not ready:
								warnings.append(DataCheckWarning(make_check_id(self, "EmailSmtpUnconfirmed"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.INFO, contact['id'], DataCheckEntityType.CONTACT, 'NA', "MX records exist, but no SMTP greeting was confirmed from this QC host; mailbox validity is unknown."))
					except (DNSException, OSError) as exc:
						log.warning("Could not check MX for %s (%s)", email_domain, type(exc).__name__)

			if(not 'phone' in contact or re.search(r'^\s*$', contact['phone'])):
				warnings.append(DataCheckWarning(make_check_id(self, "PhoneMissing"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.WARNING, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Missing phone for contact ('phone' attribute is empty'"))
			elif(not re.search(r'^\+(?:[0-9]??){6,14}[0-9]$', contact['phone'])):
				warnings.append(DataCheckWarning(make_check_id(self, "PhoneInvalid"), "", dir.getContactNN(contact['id']), DataCheckWarningLevel.ERROR, contact['id'], DataCheckEntityType.CONTACT, 'NA', "Phone number for contact does not conform to the E.123 international standard (means starts with + sign, no spaces) - offending phone number in 'phone' attribute: " + contact['phone']))
		cache.close()
		return warnings
