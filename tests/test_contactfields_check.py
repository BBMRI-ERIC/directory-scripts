"""Test contactfields check behavior."""

from types import SimpleNamespace

import __main__
import logging
import socket
from time import time
from unittest.mock import Mock, MagicMock

import pytest
import checks.ContactFields as fields

from checks.ContactFields import ContactFields


class ContactFieldsDirectoryStub:
    """Expose contact emails and owners covering placeholder domains and country mismatches.
    """
    def __init__(self):
        """Populate malformed-contact and owner-country lookup cases.
        """
        self.contacts = [
            {
                "id": "ct_placeholder",
                "email": "person@example.org",
                "country": "NL",
                "biobanks": [{"id": "bbmri-eric:ID:NL_PLACEHOLDER"}],
            },
            {
                "id": "ct_unknown_placeholder",
                "email": "person@unknown.de",
                "country": "DE",
                "biobanks": [{"id": "bbmri-eric:ID:DE_UNKNOWN_PLACEHOLDER"}],
            },
            {
                "id": "ct_test_placeholder",
                "email": "person@test.com",
                "country": "DE",
                "biobanks": [{"id": "bbmri-eric:ID:DE_TEST_PLACEHOLDER"}],
            },
            {
                "id": "ct_country_mismatch",
                "email": "person@clinic.cz",
                "country": "DE",
                "collections": [{"id": "bbmri-eric:ID:DE_MAIN:collection:COL1"}],
            },
            {
                "id": "ct_generic_ok",
                "email": "person@gmail.com",
                "country": "DE",
                "biobanks": [{"id": "bbmri-eric:ID:DE_GENERIC"}],
            },
            {
                "id": "ct_ext_ok",
                "email": "person@clinic.cz",
                "country": "DE",
                "biobanks": [{"id": "bbmri-eric:ID:EXT_DE_EXTERNAL"}],
            },
        ]
        self.biobanks = {
            "bbmri-eric:ID:NL_PLACEHOLDER": {
                "id": "bbmri-eric:ID:NL_PLACEHOLDER",
                "country": "NL",
            },
            "bbmri-eric:ID:DE_MAIN": {
                "id": "bbmri-eric:ID:DE_MAIN",
                "country": "DE",
            },
            "bbmri-eric:ID:DE_UNKNOWN_PLACEHOLDER": {
                "id": "bbmri-eric:ID:DE_UNKNOWN_PLACEHOLDER",
                "country": "DE",
            },
            "bbmri-eric:ID:DE_TEST_PLACEHOLDER": {
                "id": "bbmri-eric:ID:DE_TEST_PLACEHOLDER",
                "country": "DE",
            },
            "bbmri-eric:ID:DE_GENERIC": {
                "id": "bbmri-eric:ID:DE_GENERIC",
                "country": "DE",
            },
            "bbmri-eric:ID:EXT_DE_EXTERNAL": {
                "id": "bbmri-eric:ID:EXT_DE_EXTERNAL",
                "country": "DE",
            },
        }
        self.collection_biobank_map = {
            "bbmri-eric:ID:DE_MAIN:collection:COL1": "bbmri-eric:ID:DE_MAIN",
        }

    def getContacts(self):
        """Return synthetic contact records available to the code under test.

        Returns:
            The synthetic contact records available to the code under test.
        """
        return self.contacts

    def getContactNN(self, contact_id):
        """Return fixture national-node code for the requested contact.

        Args:
            contact_id: Contact identifier whose fixture national-node code this stub returns.

        Returns:
            The fixture national-node code for the requested contact.
        """
        for contact in self.contacts:
            if contact["id"] == contact_id:
                return contact["country"]
        raise KeyError(contact_id)

    def getCollectionBiobankId(self, collection_id):
        """Return fixture parent-biobank identifier for the requested collection.

        Args:
            collection_id: Collection identifier whose fixture parent-biobank ID this stub returns.

        Returns:
            The fixture parent-biobank identifier for the requested collection.
        """
        return self.collection_biobank_map[collection_id]

    def getBiobankById(self, biobank_id):
        """Return synthetic biobank record selected by the requested identifier, or `None` when absent.

        Args:
            biobank_id: Biobank identifier whose fixture record this stub returns or omits.

        Returns:
            The synthetic biobank record selected by the requested identifier, or `None` when absent.
        """
        return self.biobanks.get(biobank_id)


def test_contactfields_reports_placeholder_and_country_suffix_email_warnings():
    """Verify contactfields reports placeholder and country suffix email warnings.

    Returns:
        None. Verifies contactfields reports placeholder and country suffix email warnings.
    """
    __main__.remoteCheckList = ["emails"]
    args = SimpleNamespace(disableChecksRemote=["emails"], purgeCaches=[])

    warnings = ContactFields().check(ContactFieldsDirectoryStub(), args)
    warnings_by_contact = {}
    for warning in warnings:
        warnings_by_contact.setdefault(warning.directoryEntityID, []).append(warning)

    placeholder_warning_ids = {
        warning.dataCheckID for warning in warnings_by_contact["ct_placeholder"]
    }
    assert "CTF:EmailPlaceholder" in placeholder_warning_ids
    assert "CTF:EmailCountrySuffix" not in placeholder_warning_ids

    unknown_placeholder_warning_ids = {
        warning.dataCheckID
        for warning in warnings_by_contact["ct_unknown_placeholder"]
    }
    assert "CTF:EmailPlaceholder" in unknown_placeholder_warning_ids
    assert "CTF:EmailCountrySuffix" not in unknown_placeholder_warning_ids

    test_placeholder_warning_ids = {
        warning.dataCheckID
        for warning in warnings_by_contact["ct_test_placeholder"]
    }
    assert "CTF:EmailPlaceholder" in test_placeholder_warning_ids
    assert "CTF:EmailCountrySuffix" not in test_placeholder_warning_ids

    mismatch_warning_ids = {
        warning.dataCheckID for warning in warnings_by_contact["ct_country_mismatch"]
    }
    assert "CTF:EmailCountrySuffix" in mismatch_warning_ids
    mismatch_warning = next(
        warning
        for warning in warnings_by_contact["ct_country_mismatch"]
        if warning.dataCheckID == "CTF:EmailCountrySuffix"
    )
    assert ".cz" in mismatch_warning.message
    assert "DE" in mismatch_warning.message

    generic_warning_ids = {
        warning.dataCheckID for warning in warnings_by_contact.get("ct_generic_ok", [])
    }
    assert "CTF:EmailCountrySuffix" not in generic_warning_ids

    ext_warning_ids = {
        warning.dataCheckID for warning in warnings_by_contact.get("ct_ext_ok", [])
    }
    assert "CTF:EmailCountrySuffix" not in ext_warning_ids


def test_contactfields_skips_remote_email_checks_when_resolver_is_missing(caplog):
    """Keep local checks active when the optional DNS resolver is missing.

    Args:
        caplog: Pytest log-capture fixture used to inspect emitted log records.

    Returns:
        None. Verifies contactfields skips remote email checks when validate email package is missing.
    """
    __main__.remoteCheckList = ["emails"]
    args = SimpleNamespace(disableChecksRemote=[], purgeCaches=[])

    plugin = ContactFields()
    original_validator = plugin.check.__globals__["mx_resolver"]
    plugin.check.__globals__["mx_resolver"] = None
    try:
        with caplog.at_level(logging.WARNING):
            warnings = plugin.check(ContactFieldsDirectoryStub(), args)
    finally:
        plugin.check.__globals__["mx_resolver"] = original_validator

    assert any("dnspython" in message for message in caplog.messages)
    assert "CTF:EmailPlaceholder" in {warning.dataCheckID for warning in warnings}
    assert "CTF:EmailCountrySuffix" in {warning.dataCheckID for warning in warnings}
    assert "CTF:EmailUnreachable" not in {warning.dataCheckID for warning in warnings}


def test_contact_probe_queries_only_mail_domain(monkeypatch, tmp_path):
    """The DNS resolver receives only domains and no connection to a mail server.

    Args:
        monkeypatch: Replaces the optional resolver and sets an isolated cache root.
        tmp_path: Temporary directory for the QC cache.

    Returns:
        None. Non-placeholder domains receive bounded DNS MX queries only.
    """
    from unittest.mock import Mock
    plugin = ContactFields()
    resolver = Mock()
    resolver.resolve.return_value = [SimpleNamespace(exchange=".")]
    monkeypatch.setitem(plugin.check.__globals__, "mx_resolver", resolver)
    monkeypatch.setattr(__main__, "remoteCheckList", ["emails"], raising=False)
    monkeypatch.chdir(tmp_path)
    warnings = plugin.check(ContactFieldsDirectoryStub(), SimpleNamespace(disableChecksRemote=[], purgeCaches=[]))
    resolver.resolve.assert_any_call("clinic.cz", "MX", lifetime=5, search=False)
    assert all("@" not in call.args[0] for call in resolver.resolve.call_args_list)
    assert "CTF:EmailUnreachable" in {warning.dataCheckID for warning in warnings}


@pytest.mark.parametrize("smtp,disabled,exchange,expected", [
    (True, [], "mx.example.", 1), (False, [], "mx.example.", 0),
    (True, ["emails"], "mx.example.", 0), (True, [], ".", 0),
])
def test_smtp_requires_opt_in_and_mx(monkeypatch, tmp_path, smtp, disabled, exchange, expected):
    """Verify DNS gating, domain caching, and separate inconclusive SMTP findings.

    Args:
        monkeypatch: Replaces DNS and SMTP with offline fixtures.
        tmp_path: Isolated QC cache.
        smtp: Whether the operator requested the server check.
        disabled: Remote checks suppressed by the operator.
        exchange: MX answer (a dot means the domain does not accept mail).
        expected: Number of probes expected for two contacts sharing a domain.

    Returns:
        None. Neither a stale DNS-only cache nor a second contact changes the policy.
    """
    directory = ContactFieldsDirectoryStub()
    directory.contacts = [dict(id=str(n), country="DE", email=f"user{n}@clinic.test") for n in range(2)]
    resolver = Mock()
    resolver.resolve.return_value = MagicMock(expiration=time() + 300)
    resolver.resolve.return_value.__iter__.return_value = [SimpleNamespace(exchange=exchange, preference=10)]
    probe = Mock(return_value=False)
    monkeypatch.setattr(fields, "mx_resolver", resolver)
    monkeypatch.setattr(fields, "smtp_greeting_available", probe)
    monkeypatch.setattr(__main__, "remoteCheckList", ["emails"], raising=False)
    monkeypatch.chdir(tmp_path)
    options = SimpleNamespace(disableChecksRemote=disabled, purgeCaches=[], check_email_smtp=False)
    plugin = ContactFields()
    plugin.check(directory, options)
    options.check_email_smtp = smtp
    result = plugin.check(directory, options)
    assert resolver.resolve.call_count == (0 if disabled else 1)
    assert probe.call_count == expected
    ids = [w.dataCheckID for w in result]
    assert ids.count("CTF:EmailSmtpUnconfirmed") == 2 * expected
    assert ids.count("CTF:EmailUnreachable") == (2 if exchange == "." else 0)
    if expected:
        probe.assert_called_once_with(("mx.example.",))


def test_smtp_does_not_use_expired_mx(monkeypatch, tmp_path):
    """Recheck DNS after TTL expiry rather than contacting a former mail server.

    Args:
        monkeypatch: Installs simulated DNS answers and a recording SMTP probe.
        tmp_path: Isolated QC cache across two runs.

    Returns:
        None. After a null MX replaces a zero-TTL answer, no socket is opened.
    """
    directory = ContactFieldsDirectoryStub()
    directory.contacts = [dict(id="one", country="DE", email="user@clinic.test")]
    positive = MagicMock(expiration=time() - 1)
    positive.__iter__.return_value = [SimpleNamespace(exchange="old.example.", preference=0)]
    negative = MagicMock(expiration=time() + 100)
    negative.__iter__.return_value = [SimpleNamespace(exchange=".", preference=0)]
    resolver = Mock()
    resolver.resolve.side_effect = [positive, negative]
    monkeypatch.setattr(fields, "mx_resolver", resolver)
    probe = Mock(return_value=False)
    monkeypatch.setattr(fields, "smtp_greeting_available", probe)
    monkeypatch.setattr(__main__, "remoteCheckList", ["emails"], raising=False)
    monkeypatch.chdir(tmp_path)
    args = SimpleNamespace(disableChecksRemote=[], purgeCaches=[], check_email_smtp=False)
    ContactFields().check(directory, args)
    args.check_email_smtp = True
    result = ContactFields().check(directory, args)
    assert "CTF:EmailUnreachable" in {w.dataCheckID for w in result}
    probe.assert_not_called()


@pytest.mark.parametrize("addresses,greeting,reachable", [
    (["8.8.8.8"], b"220 ready\r\n", True),
    (["8.8.8.8"], b"421 try later\r\n", False),
    (["8.8.8.8", "127.0.0.1"], b"220 ready\r\n", False),
])
def test_smtp_greeting_from_pinned_public_ip(monkeypatch, addresses, greeting, reachable):
    """Use only public MX addresses and verify a greeting without sending commands.

    Args:
        monkeypatch: Substitutes DNS and socket operations.
        addresses: Synthetic IPv4 DNS answers for the mail host.
        greeting: Bytes available after connecting.
        reachable: Whether an SMTP service was confirmed.

    Returns:
        None. Forbidden destinations are never contacted, even in a mixed answer.
    """
    resolver = Mock()
    resolver.resolve.side_effect = [[SimpleNamespace(address=ip) for ip in addresses], []]
    monkeypatch.setattr(fields, "mx_resolver", resolver)
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    client.recv.side_effect = [greeting, b""]
    monkeypatch.setattr(socket, "socket", factory)
    assert fields.smtp_greeting_available(("mx.example.",)) is reachable
    if len(addresses) == 1:
        client.connect.assert_called_once_with((addresses[0], 25))
        client.send.assert_not_called()
        client.sendall.assert_not_called()
    else:
        factory.assert_not_called()


def test_smtp_tries_next_mx_and_accepts_fragmented_greeting(monkeypatch):
    """A refused primary does not prevent confirmation from a backup MX.

    Args:
        monkeypatch: Provides both MX address responses and synthetic sockets.

    Returns:
        None. The second exchanger's complete multiline greeting confirms service.
    """
    resolver = Mock()
    resolver.resolve.side_effect = [[SimpleNamespace(address="8.8.8.8")], [],
                                    [], [SimpleNamespace(address="2606:4700:4700::1111")]]
    monkeypatch.setattr(fields, "mx_resolver", resolver)
    first, second = MagicMock(), MagicMock()
    first.__enter__.return_value.connect.side_effect = ConnectionRefusedError()
    backup = second.__enter__.return_value
    backup.recv.side_effect = [b"220-first\r", b"\n220 ready\r\n"]
    monkeypatch.setattr(socket, "socket", Mock(side_effect=[first, second]))
    assert fields.smtp_greeting_available(("primary.test.", "backup.test."))
    backup.connect.assert_called_once_with(("2606:4700:4700::1111", 25))


def test_dns_timeout_never_contacts_smtp(monkeypatch, tmp_path):
    """A transient DNS failure neither authorizes SMTP nor invalidates an address.

    Args:
        monkeypatch: Substitutes a DNS timeout and a mock SMTP service.
        tmp_path: Isolated disk cache for the plugin.

    Returns:
        None. No SMTP connection or negative reachability finding is generated.
    """
    resolver = Mock(NXDOMAIN=LookupError, NoAnswer=LookupError)
    monkeypatch.setattr(fields, "DNSException", TimeoutError)
    resolver.resolve.side_effect = TimeoutError()
    monkeypatch.setattr(fields, "mx_resolver", resolver)
    probe = Mock()
    monkeypatch.setattr(fields, "smtp_greeting_available", probe)
    monkeypatch.setattr(__main__, "remoteCheckList", ["emails"], raising=False)
    monkeypatch.chdir(tmp_path)
    args = SimpleNamespace(disableChecksRemote=[], purgeCaches=[], check_email_smtp=True)
    warnings = ContactFields().check(ContactFieldsDirectoryStub(), args)
    assert not {w.dataCheckID for w in warnings} & {"CTF:EmailSmtpUnconfirmed", "CTF:EmailUnreachable"}
    probe.assert_not_called()
