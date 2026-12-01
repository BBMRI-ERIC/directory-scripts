#!/usr/bin/python3
# vim:ts=4:sw=4:tw=0:sts=4:et

"""Run plugin-based data-quality checks against a Directory snapshot."""

import pprint
import re
import logging as log
import time
from typing import List
import os.path


from cli_interrupts import log_keyboard_interrupt
from cli_common import (
    add_validation_warning_argument,
    build_directory_kwargs,
    add_directory_auth_arguments,
    add_directory_schema_argument,
    add_logging_arguments,
    add_no_stdout_argument,
    add_plugin_disable_argument,
    add_purge_cache_arguments,
    add_remote_check_disable_arguments,
    add_withdrawn_scope_arguments,
    add_xlsx_output_argument,
    build_parser,
    configure_logging,
)
from validation_helpers import build_validation_warning_handler
from plugin_manager_compat import BUNDLED_CHECKS, PluginManager
from yapsy.IPlugin import IPlugin
import inspect

from customwarnings import DataCheckWarning
from fix_proposals import write_fix_plan
from warningscontainer import WarningsContainer
from nncontacts import NNContacts
from directory import Directory
from vocabulary_status import prepare_vocabulary_context, print_vocabulary_context
from warning_suppressions import (
    DEFAULT_WARNING_SUPPRESSIONS_PATH,
    load_warning_suppressions_detailed,
    summarize_suppression_diagnostics,
)

from orphacodes import OrphaCodes

disabledChecks = {
#       "SemiemptyFields" : {"bbmri-eric:ID:NO_HUNT", "bbmri-eric:ID:NO_Janus"}
    }

pp = pprint.PrettyPrinter(indent=4)

class SafePluginManager(PluginManager):
    """Load only plugins whose module contains a declared compatible class.

    Plugin import failures are treated as invalid candidates so a malformed
    optional check cannot abort discovery of the remaining checks.
    """

    def isCorrectPlugin(self, candidate, category_name):
        """Check whether a candidate module exposes the requested plugin type.

        Args:
            candidate: Yapsy candidate whose module is loaded for inspection.
            category_name: Registered Yapsy category used to select the
                compatible interface class.

        Returns:
            ``True`` only when the module defines a subclass of the category
            interface; otherwise ``False``, including load failures.
        """
        try:
            module = candidate.load()
            for element in vars(module).values():
                if inspect.isclass(element) and issubclass(element, self.categories_interfaces[category_name]):
                    return True
            return False
        except Exception:
            return False

log.getLogger('yapsy').setLevel(log.INFO)

#simplePluginManager = PluginManager()
simplePluginManager = SafePluginManager(categories_filter={"Default": IPlugin})
simplePluginManager.setPluginPlaces([str(BUNDLED_CHECKS)])
simplePluginManager.collectPlugins()

pluginList = []
for pluginInfo in simplePluginManager.getAllPlugins():
    pluginList.append(os.path.basename(pluginInfo.path))

remoteCheckList = ['emails', 'geocoding', 'URLs']
cachesList = ['directory', 'emails', 'geocoding', 'URLs']

parser = build_parser()
add_logging_arguments(parser)
add_directory_auth_arguments(parser)
add_directory_schema_argument(parser, default='ERIC')
add_xlsx_output_argument(parser)
add_no_stdout_argument(parser)
add_validation_warning_argument(parser)
add_withdrawn_scope_arguments(
    parser,
    include_help_text="include explicitly and logically withdrawn biobanks/collections in checks",
    only_help_text="run checks only on explicitly or logically withdrawn biobanks/collections",
)
add_remote_check_disable_arguments(parser, remoteCheckList)
add_plugin_disable_argument(parser, pluginList)
add_purge_cache_arguments(parser, cachesList)
parser.add_argument('-O', '--orphacodes-mapfile', dest='orphacodesfile', nargs=1,
                    help='file name of Orpha code mappings from http://www.orphadata.org/cgi-bin/ORPHAnomenclature.html')
parser.add_argument(
    '--vocabulary-guidance', default=None,
    help='reviewed vocabulary migration JSON (default: bundled guidance)',
)
parser.add_argument(
    '--refresh-vocabulary-reference', action='store_true',
    help='refresh schema and vocabulary references without purging entity caches',
)
parser.add_argument(
    '--offline-reference', action='store_true',
    help='use only cached schema/vocabulary references; unavailable paths are skipped',
)
parser.add_argument(
    '--warning-suppressions',
    dest='warning_suppressions',
    default=str(DEFAULT_WARNING_SUPPRESSIONS_PATH),
    help='JSON file mapping check IDs to entity IDs whose warnings should be suppressed as known false positives',
)
parser.add_argument(
    '-U',
    '--export-update-plan',
    dest='update_plan',
    default=None,
    help='write structured fix proposals attached to warnings into the provided JSON update-plan file',
)

parser.set_defaults(disableChecksRemote = [], disablePlugins = [], purgeCaches=[])


# Main code


EXIT_OK = 0
EXIT_ABORTED = 3


def collect_known_check_ids_and_prefixes():
    """Collect check IDs and visible prefixes for suppression diagnostics.

    Returns:
        Two sets containing declared check IDs and plugin-prefix families from
        the loaded Yapsy plugins.
    """
    check_ids = set()
    check_prefixes = set()
    for plugin_info in simplePluginManager.getAllPlugins():
        plugin_obj = plugin_info.plugin_object
        prefix = getattr(plugin_obj, "CHECK_ID_PREFIX", None)
        if not prefix:
            prefix = getattr(plugin_obj.__class__, "CHECK_ID_PREFIX", None)
        if not prefix:
            prefix = plugin_info.name
        if prefix:
            check_prefixes.add(prefix)
        module = inspect.getmodule(plugin_obj.__class__)
        check_docs = getattr(module, "CHECK_DOCS", None)
        if isinstance(check_docs, dict):
            for check_id in check_docs.keys():
                check_ids.add(str(check_id))
    return check_ids, check_prefixes


def main() -> int:
    """Run configured quality checks and write the requested warning outputs.

    Returns:
        ``EXIT_OK`` after successful checking or ``EXIT_ABORTED`` when the
        user interrupts the run. Directory access, XLSX output, and optional
        fix-plan writing are controlled by parsed command-line arguments.
    """
    args = parser.parse_args()

    if args.schema != "ERIC" and not args.token and not (args.username and args.password):
        parser.error(
            "Checking a non-ERIC schema requires -t/--token or -u/--username and -p/--password, "
            "or DIRECTORYTOKEN or DIRECTORYUSERNAME/DIRECTORYPASSWORD in .env."
        )

    configure_logging(args)

    try:
        dir = Directory(**build_directory_kwargs(args, pp=pp))
        vocabulary_context = prepare_vocabulary_context(dir, args)
        print_vocabulary_context(vocabulary_context)
        dir.prepare_ai_cache_checksum_state()
        validation_warn = build_validation_warning_handler(
            enabled=not getattr(args, "suppress_validation_warnings", False),
            logger=log.getLogger("validation"),
        )
        known_check_ids, known_check_prefixes = collect_known_check_ids_and_prefixes()
        suppression_result = load_warning_suppressions_detailed(args.warning_suppressions, warn=validation_warn)
        known_entities = {
            "BIOBANK": {entity["id"] for entity in dir.getBiobanks()},
            "COLLECTION": {entity["id"] for entity in dir.getCollections()},
            "CONTACT": {entity["id"] for entity in dir.getContacts()},
            "NETWORK": {entity["id"] for entity in dir.getNetworks()},
            "SERVICE": {entity["id"] for entity in dir.getServices()},
        }
        for diagnostic in summarize_suppression_diagnostics(
            suppression_result.entries,
            known_check_ids=known_check_ids,
            known_check_prefixes=known_check_prefixes,
            known_entities=known_entities,
        ):
            validation_warn(diagnostic)
        warningContainer = WarningsContainer(suppression_result.warning_suppressions)

        orphacodes = None
        if args.orphacodesfile is not None:
            orphacodes = OrphaCodes(args.orphacodesfile[0])
            dir.setOrphaCodesMapper(orphacodes)

        log.info('Total biobanks: ' + str(dir.getBiobanksCount()))
        log.info('Total collections: ' + str(dir.getCollectionsCount()))

        log.debug('MMCI collections: ')
        if args.debug:
            for biobank in dir.getBiobanks():
                if(re.search('MMCI', biobank['id'])):
                    pp.pprint(biobank)
                    collections = dir.getGraphBiobankCollectionsFromBiobank(biobank['id'])
                    for e in collections.edges:
                        print("   "+str(e[0])+" -> "+str(e[1]))

            for collection in dir.getCollections():
                if(re.search('MMCI', collection['id'])):
                    pp.pprint(collection)

        for pluginInfo in simplePluginManager.getAllPlugins():
            if os.path.basename(pluginInfo.path) in args.disablePlugins:
                continue
            simplePluginManager.activatePluginByName(pluginInfo.name)
            start_time = time.perf_counter()
            warnings = pluginInfo.plugin_object.check(dir, args)
            end_time = time.perf_counter()
            log.info('   ... check finished in ' + "%0.3f" % (end_time-start_time) + 's')
            if len(warnings) > 0:
               for w in warnings:
                   warningContainer.newWarning(w)

        if args.debug:
            warningContainer.dumpSuppressedWarningsDebug()

        for diagnostic in sorted(set(vocabulary_context["diagnostics"])):
            validation_warn(diagnostic)

        if not args.nostdout:
            log.info("Outputting warnings on stdout")
            warningContainer.dumpWarnings()
        if args.outputXLSX is not None:
            log.info("Outputting warnings in Excel file " + args.outputXLSX[0])
            allBiobanks = {}
            allCollections = {}
            for biobank in dir.getBiobanks():
                allBiobanks[biobank['id']] = str(dir.isBiobankWithdrawn(biobank['id']))
            for collection in dir.getCollections():
                allCollections[collection['id']] = str(dir.isCollectionWithdrawn(collection['id']))
            warningContainer.dumpWarningsXLSX(args.outputXLSX, allBiobanks, allCollections, True)
        if args.update_plan:
            log.info("Outputting structured fix proposals in JSON update plan %s", args.update_plan)
            payload = write_fix_plan(
                args.update_plan,
                warningContainer.getWarnings(),
                schema=dir.getSchema(),
                include_withdrawn=bool(getattr(args, "include_withdrawn", False)),
                only_withdrawn=bool(getattr(args, "only_withdrawn", False)),
                suppressions=suppression_result.fix_suppressions,
            )
            log.info("   ... exported %d fix proposals", len(payload.get("updates", [])))
        return EXIT_OK
    except KeyboardInterrupt:
        log_keyboard_interrupt("data-check.py", action="directory retrieval/check execution")
        return EXIT_ABORTED


if __name__ == "__main__":
    raise SystemExit(main())
