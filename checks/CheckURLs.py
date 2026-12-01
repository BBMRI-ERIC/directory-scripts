# vim:ts=8:sw=8:tw=0:noet

"""Validate Directory URLs and report malformed or unreachable targets."""

from typing import List
from hashlib import sha256
import re
from urllib3.exceptions import HTTPError
from public_url_probe import public_http_status
import logging as log
import os

# this is ugly and only for assertive programming
import __main__ 

from yapsy.IPlugin import IPlugin
from customwarnings import DataCheckWarningLevel, DataCheckWarning, DataCheckEntityType, make_check_id

from diskcache import Cache

cache = None

def testURL (URL : str, URLErrorWarning : DataCheckWarning) -> List[DataCheckWarning]:
	"""Validate one URL locally and remotely, reusing the module disk cache.

	Args:
	    URL: URL string to validate for HTTP(S) scheme and optional reachability.
	    URLErrorWarning: Preconfigured warning whose message is extended when validation fails.

	Returns:
	    A list containing the supplied warning for a detected failure, or an empty list for an accepted URL; the cached result may be reused on later calls.
	"""
	key = "public-web-v2:" + sha256(URL.encode("utf-8")).hexdigest()
	reason = cache.get(key)
	if reason is None:
		try:
			status = public_http_status(URL)
			reason = "" if 200 <= status < 300 else f"returned HTTP {status}"
		except ValueError:
			reason = "is not a permitted public web address or redirect"
		except (OSError, HTTPError) as exc:
			reason = f"could not be reached ({type(exc).__name__})"
		cache.set(key, reason, expire=3600 if reason else 86400)
	log.info("Checked %s: %s", URLErrorWarning.message, reason or "OK")
	if reason:
		URLErrorWarning.message += " " + reason
		return [URLErrorWarning]
	return []

# Machine-readable check documentation for the manual generator and other tooling.
# Keep severity/entity/fields aligned with the emitted DataCheckWarning(...) calls.
CHECK_DOCS = {'URL:BBInvalid': {'entity': 'BIOBANK',
                          'fields': ['url'],
                          'severity': 'ERROR',
                          'summary': 'Biobank URL'},
 'URL:CollDataInvalid': {'entity': 'COLLECTION',
                                       'fields': ['data_access_uri'],
                                       'severity': 'ERROR',
                                       'summary': 'Data access URL for collection'},
 'URL:CollImageInvalid': {'entity': 'COLLECTION',
                                        'fields': ['image_access_uri'],
                                        'severity': 'ERROR',
                                        'summary': 'Image access URL for collection'},
 'URL:CollSampleInvalid': {'entity': 'COLLECTION',
                                         'fields': ['sample_access_uri'],
                                         'severity': 'ERROR',
                                         'summary': 'Sample access URL for collection'},
 'URL:BBMissing': {'entity': 'BIOBANK',
                   'fields': ['url'],
                   'severity': 'WARNING',
                   'summary': 'Missing URL'}}

class CheckURLs(IPlugin):
	"""Validate configured biobank and collection URLs with an optional remote probe.

	The plugin performs local scheme checks and, unless disabled, cached HTTP requests. It records URL failures as warnings and never writes Directory data.
	"""
	CHECK_ID_PREFIX = "URL"
	def check(self, dir, args):
		"""Inspect URL fields and return formatting or reachability warnings.

		Args:
		    dir: Loaded Directory view providing visible biobanks, collections, contacts, and node identifiers.
		    args: Runner options listing disabled remote checks and caches to purge; the URLs entries control network probes and the URL disk cache.

		Returns:
		    URL warnings for malformed, unreachable, or unsuccessful links.
		"""
		warnings = []
		log.info("Running URL checks (CheckURLs)")
		assert 'URLs' in __main__.remoteCheckList
		if 'URLs' in args.disableChecksRemote:
			return warnings

		cache_dir = 'data-check-cache/URLs'
		if not os.path.exists(cache_dir):
			os.makedirs(cache_dir)
		global cache
		cache = Cache(cache_dir)
		if 'URLs' in args.purgeCaches:
			cache.clear()
                
		log.info("Testing biobank URLs")
		for biobank in dir.getBiobanks():
			if not 'url' in biobank or re.search(r'^\s*$', biobank['url']):
				warnings.append(DataCheckWarning(make_check_id(self, "BBMissing"), "", dir.getBiobankNN(biobank['id']), DataCheckWarningLevel.WARNING, biobank['id'], DataCheckEntityType.BIOBANK, str(biobank['withdrawn']), "Missing URL"))
			else:
				URLwarnings = testURL(biobank['url'], 
						DataCheckWarning(make_check_id(self, "BBInvalid"), "", dir.getBiobankNN(biobank['id']), DataCheckWarningLevel.ERROR, biobank['id'], DataCheckEntityType.BIOBANK, str(biobank['withdrawn']), "Biobank URL")
						)
				warnings += URLwarnings

		log.info("Testing collection URLs")
		for collection in dir.getCollections():
			# non-existence of access URIs is tested in the access policy checks - here we only check validity of the URL if it exists
			if 'data_access_uri' in collection and not re.search(r'^\s*$', collection['data_access_uri']):
				URLwarnings = testURL(collection['data_access_uri'],
						DataCheckWarning(make_check_id(self, "CollDataInvalid"), "", dir.getCollectionNN(collection['id']), DataCheckWarningLevel.ERROR, collection['id'], DataCheckEntityType.COLLECTION, str(collection['withdrawn']), "Data access URL for collection")
						)
				warnings += URLwarnings

			if 'sample_access_uri' in collection and not re.search(r'^\s*$', collection['sample_access_uri']):
				URLwarnings = testURL(collection['sample_access_uri'],
						DataCheckWarning(make_check_id(self, "CollSampleInvalid"), "", dir.getCollectionNN(collection['id']), DataCheckWarningLevel.ERROR, collection['id'], DataCheckEntityType.COLLECTION, str(collection['withdrawn']), "Sample access URL for collection")
						)
				warnings += URLwarnings
			if 'image_access_uri' in collection and not re.search(r'^\s*$', collection['image_access_uri']):
				URLwarnings = testURL(collection['image_access_uri'],
						DataCheckWarning(make_check_id(self, "CollImageInvalid"), "", dir.getCollectionNN(collection['id']), DataCheckWarningLevel.ERROR, collection['id'], DataCheckEntityType.COLLECTION, str(collection['withdrawn']), "Image access URL for collection")
						)
				warnings += URLwarnings

		cache.close()
		return warnings
