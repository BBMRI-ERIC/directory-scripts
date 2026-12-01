#!/usr/bin/python3
"""Export BBMRI Cohorts network statistics, fact summaries, and QC workbooks."""

#############
## Imports ##
#############

# External
import pprint
import logging as log
import pandas as pd
import time
import os.path

# Internal
from cli_common import (
    add_directory_auth_arguments,
    add_directory_schema_argument,
    add_fact_sheet_summary_arguments,
    add_logging_arguments,
    add_no_stdout_argument,
    add_optional_xlsx_output_argument,
    add_plugin_disable_argument,
    add_purge_cache_arguments,
    add_remote_check_disable_arguments,
    add_withdrawn_scope_arguments,
    add_xlsx_output_argument,
    build_directory_kwargs,
    build_parser,
    configure_logging,
    warn_if_no_star_fact_sums_enabled,
)
from directory import Directory
from fact_sheet_summary import (
    build_fact_sheet_summary,
    build_fact_sheet_xlsx_tables,
    print_fact_sheet_summary,
)
#from checks.BBMRICohorts import BBMRICohorts
from warningscontainer import WarningsContainer
from plugin_manager_compat import BUNDLED_CHECKS, PluginManager
from yapsy.IPlugin import IPlugin
from xlsxutils import write_xlsx_tables


# Functions

def getCollBBNetwork(network, networkname, biobankId, biobank, coll_list : list, bb_list : list, checkedBbsIds : list):
    """Append a network-matching collection and its biobank only once.

    Args:
        network: Current collection network reference mapping.
        networkname: Network identifier selected by the enclosing export loop.
        biobankId: Parent biobank identifier for the enclosing ``collection``.
        biobank: Parent biobank mapping appended on its first encounter.
        coll_list: Mutable selected-collection list to extend on a match.
        bb_list: Mutable selected-biobank list to extend on first match.
        checkedBbsIds: Mutable biobank-ID list used for deduplication.

    Returns:
        The same three mutable lists after any matching additions.

    Side Effects:
        Reads the enclosing global ``collection`` and may mutate all list inputs.
    """
    if network['id'] == networkname:
        coll_list.append(collection)
        if biobankId not in checkedBbsIds:
            bb_list.append(biobank)
            checkedBbsIds.append(biobankId)
    return coll_list, bb_list, checkedBbsIds

def addColletion2Df(collList : list, network : str, entity : str, df : pd.DataFrame, df_coll : pd.DataFrame, df_collFactsSampleNumber : pd.DataFrame):
    """Append cohort collection, quality, and all-star fact evidence to dataframes.

    Args:
        collList: Selected collection mappings to summarize.
        network: Network label written into every appended row.
        entity: Entity label written into every appended row.
        df: Mutable aggregate-statistics dataframe.
        df_coll: Mutable collection-detail dataframe.
        df_collFactsSampleNumber: Mutable all-star sample-evidence dataframe.

    Returns:
        The same three mutated dataframes in aggregate/detail/fact order.

    Side Effects:
        Appends rows, reads global warning/error IDs and Directory state, and logs
        one line per collection.
    """
    for coll in collList:
        nrSampDonProv = 'N'
        collsFactsSamples = 0
        factsProvided = 'N'
        warningProvided = 'N'
        errorProvided = 'N'
        df_coll.loc[len(df_coll)] = [network,entity,str(coll['country']['id']),str(coll['name']),str(coll['id'])]
        if 'size' in coll and 'number_of_donors' in coll:
            if isinstance(coll['size'], int) and isinstance(coll['number_of_donors'], int):
                nrSampDonProv = 'Y'

        # Facts table: report all-star observations only; never add fact rows.
        if coll['facts'] != []:
            fact_summary = build_fact_sheet_summary([coll], dir)
            all_star_sample_rows = [
                row
                for row in fact_summary["all_star_rows"]
                if isinstance(row.get("number_of_samples"), int)
            ]
            if all_star_sample_rows:
                factsProvided = 'Y'
                for row in all_star_sample_rows:
                    df_collFactsSampleNumber.loc[len(df_collFactsSampleNumber)] = [
                        network,
                        entity,
                        str(coll['country']['id']),
                        str(coll['name']),
                        str(coll['id']),
                        str(row.get("fact_id", "")),
                        int(row["number_of_samples"]),
                    ]
                if len(all_star_sample_rows) == 1:
                    collsFactsSamples = int(all_star_sample_rows[0]["number_of_samples"])
        if coll['id'] in collIDsWARNING:
            warningProvided = 'Y'
        if coll['id'] in collIDsERROR:
            errorProvided = 'Y'
        log.info(network + '\t' + entity + '\t' + str(coll['country']['id']))
        df.loc[len(df)] = [network,entity,str(coll['country']['id']),str(nrSampDonProv),str(factsProvided),int(collsFactsSamples),str(errorProvided),str(warningProvided)]
    return df, df_coll, df_collFactsSampleNumber

def addBB2Df(BBList : list, network : str, entity : str, df : pd.DataFrame, df_bb : pd.DataFrame):
    """Append cohort biobank placeholder statistics and detail rows.

    Args:
        BBList: Selected biobank mappings to add.
        network: Network label written into every appended row.
        entity: Entity label written into every appended row.
        df: Mutable aggregate-statistics dataframe.
        df_bb: Mutable biobank-detail dataframe.

    Returns:
        The same two mutated dataframes in aggregate/detail order.

    Side Effects:
        Appends placeholder values for biobank-only rows and logs each biobank.
    """
    for biobank_cohort in BBList:
        df.loc[len(df)] = [network,entity,str(biobank_cohort['country']['id']),'NA','NA',int(0),'NA','NA']
        df_bb.loc[len(df_bb)] = [network,entity,str(biobank_cohort['country']['id']),str(biobank_cohort['name']),str(biobank_cohort['id'])]
        log.info(network + '\t'+ entity +'\t' + str(biobank_cohort['country']['id']))
    return df, df_bb

def outputExcelBiobanksCollections(filename : str, dfBiobanks : pd.DataFrame, biobanksLabel : str, dfCollections : pd.DataFrame, collectionsLabel : str, dfStats : pd.DataFrame, statsLabel : str, dfStats2 : pd.DataFrame, statsLabel2 : str, numberSamplesFacts : pd.DataFrame, samplesFactsLabel : str, extraSheets = None):
    """Write the BBMRI Cohorts frames and optional sheets to one XLSX workbook.

    Args:
        filename: Destination XLSX path created or replaced by the shared writer.
        dfBiobanks: Biobank-detail dataframe.
        biobanksLabel: Biobank worksheet name.
        dfCollections: Collection-detail dataframe.
        collectionsLabel: Collection worksheet name.
        dfStats: First aggregate-statistics dataframe.
        statsLabel: First statistics worksheet name.
        dfStats2: Second aggregate-statistics dataframe.
        statsLabel2: Second statistics worksheet name.
        numberSamplesFacts: All-star fact sample-evidence dataframe.
        samplesFactsLabel: Fact-evidence worksheet name.
        extraSheets: Optional additional writer sheet specifications.

    Returns:
        None. Delegates non-atomic workbook creation to ``write_xlsx_tables``.
    """
    sheet_specs = [
        (dfBiobanks, biobanksLabel),
        (dfCollections, collectionsLabel),
        (dfStats, statsLabel),
        (dfStats2, statsLabel2),
        (numberSamplesFacts, samplesFactsLabel),
    ]
    if extraSheets:
        sheet_specs.extend(extraSheets)
    write_xlsx_tables(
        filename,
        sheet_specs,
    )


#############
### Main ####
#############

cachesList = ['directory', 'geocoding']

simplePluginManager = PluginManager(categories_filter={"Default": IPlugin})
simplePluginManager.setPluginPlaces([str(BUNDLED_CHECKS)])
simplePluginManager.collectPlugins()

pluginList = []
for pluginInfo in simplePluginManager.getAllPlugins():
    pluginList.append(os.path.basename(pluginInfo.path))

remoteCheckList = ['emails', 'geocoding', 'URLs']

#####################
## Parse arguments ##
#####################

parser = build_parser()
add_logging_arguments(parser)
add_directory_auth_arguments(parser)
add_directory_schema_argument(parser, default='ERIC')
add_purge_cache_arguments(parser, cachesList)
parser.add_argument('-a', '--aggregator', dest='aggregator', nargs='+', default=['Network','Entity','Country','CollWithSampleDonorProvided','CollWithFactsProvided','nrSamplesFactTables','ErrorProvided','WarningProvided'], help='Space-separated list of the aggregators used in stdout. Accepted values: Network Entity Country')
add_xlsx_output_argument(
    parser,
    default_filename='bbmri_cohorts_stats.xlsx',
    help_text='write results to the provided XLSX file',
)
add_optional_xlsx_output_argument(
    parser,
    dest='outputWEXLSX',
    short_option='-XWE',
    long_option='--warnings-xlsx',
    legacy_long_options=['--output-WE-XLSX'],
    help_text='write warnings and errors to the provided XLSX file',
)
add_no_stdout_argument(parser)
add_fact_sheet_summary_arguments(parser)
parser.add_argument('-W', '--warnings', dest='warnings', action='store_true', help='print warning information on stdout')
add_withdrawn_scope_arguments(parser)
parser.add_argument('--print-filtered-dataframe', '--print-filtered-df', dest='printDf', default=False, action="store_true", help='Print filtered data frame to stdout')
add_remote_check_disable_arguments(parser, remoteCheckList)
add_plugin_disable_argument(parser, pluginList)

parser.set_defaults(disableChecksRemote = [], disablePlugins = [], purgeCaches=[])
args = parser.parse_args()
aggregator = args.aggregator
outputXLSX = args.outputXLSX
outputWEXLSX = args.outputWEXLSX

configure_logging(args)
warn_if_no_star_fact_sums_enabled(args)

# Get info from Directory
pp = pprint.PrettyPrinter(indent=4)
dir = Directory(**build_directory_kwargs(args, pp=pp))


'''
warningsObj = BBMRICohorts()
warnings = warningsObj.check(dir, args)
collIDsERROR= [war.directoryEntityID for war in warnings if str(war.level) == 'DataCheckWarningLevel.ERROR']
collIDsWARNING= [war.directoryEntityID for war in warnings if str(war.level) == 'DataCheckWarningLevel.WARNING']
if args.warnings and len(warnings) > 0:
    warningContainer = WarningsContainer()
    for w in warnings:
           warningContainer.newWarning(w)
    warningContainer.dumpWarnings()
'''


bbmri_cohort_bb=[]
bbmri_cohort_dna_bb=[]
bbmri_cohort_coll=[]
bbmri_cohort_dna_coll=[]
bbmri_cohort_bbcoll=[]
bbmri_cohort_dna_bbcoll=[]
BBMRICohortsNetworkName = 'bbmri-eric:networkID:EU_BBMRI-ERIC:networks:BBMRI-Cohorts'
BBMRICohortsDNANetworkName = 'bbmri-eric:networkID:EU_BBMRI-ERIC:networks:BBMRI-Cohorts_DNA'

for biobank in dir.getBiobanks():
    log.debug("Analyzing collection " + biobank['id'])
    if 'network' in biobank:
        for n in biobank['network']:
            if n['id'] == BBMRICohortsNetworkName:
                bbmri_cohort_bb.append(biobank)
            if n['id'] == BBMRICohortsDNANetworkName:
                bbmri_cohort_dna_bb.append(biobank)

checkedBbsIdsCohort=[]
checkedBbsIdsCohortDNA=[]
for collection in dir.getCollections():
    log.debug("Analyzing collection " + collection['id'])
    biobankId = dir.getCollectionBiobankId(collection['id'])
    biobank = dir.getBiobankById(biobankId)
    if 'network' in collection:
        for n in collection['network']:
            bbmri_cohort_coll, bbmri_cohort_bbcoll, checkedBbsIdsCohort = getCollBBNetwork(n, BBMRICohortsNetworkName, biobankId, biobank, bbmri_cohort_coll, bbmri_cohort_bbcoll, checkedBbsIdsCohort)
            bbmri_cohort_dna_coll, bbmri_cohort_dna_bbcoll, checkedBbsIdsCohortDNA = getCollBBNetwork(n, BBMRICohortsDNANetworkName, biobankId, biobank, bbmri_cohort_dna_coll, bbmri_cohort_dna_bbcoll, checkedBbsIdsCohortDNA)
        
df  = pd.DataFrame(columns = ['Network','Entity','Country','CollWithSampleDonorProvided','CollWithFactsProvided','nrSamplesFactTables','ErrorProvided','WarningProvided'])
df_coll  = pd.DataFrame(columns = ['Network','Entity','Country','Name','ID'])
df_collFactsSampleNumber  = pd.DataFrame(columns = ['Network','Entity','Country','Name','ID','FactID','NumberOfSamples'])

# Retrieve the warnings
warningContainer = WarningsContainer()
collIDsERROR = []
collIDsWARNING = []
for pluginInfo in simplePluginManager.getAllPlugins():
    if os.path.basename(pluginInfo.path) in args.disablePlugins:
        continue
    simplePluginManager.activatePluginByName(pluginInfo.name)
    start_time = time.perf_counter()
    warnings = pluginInfo.plugin_object.check(dir, args)
    end_time = time.perf_counter()
    log.info('   ... check finished in ' + "%0.3f" % (end_time-start_time) + 's')
    collIDsERROR.extend(war.directoryEntityID for war in warnings if str(war.level) == 'DataCheckWarningLevel.ERROR')
    collIDsWARNING.extend(war.directoryEntityID for war in warnings if str(war.level) == 'DataCheckWarningLevel.WARNING')
    if args.warnings and len(warnings) > 0:
        for w in warnings:
            #if w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_coll] or w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_dna_coll]:
                #warningContainer.newWarning(w)
            if w.directoryEntityID in [bb['id'] for bb in bbmri_cohort_bb]:
                warningContainer.newWarning(w)
            elif w.directoryEntityID in [bb['id'] for bb in bbmri_cohort_dna_bb]:
                warningContainer.newWarning(w)
            elif w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_coll]:
                warningContainer.newWarning(w)
            elif w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_dna_coll]:
                warningContainer.newWarning(w)
            elif w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_bbcoll]:
                warningContainer.newWarning(w)
            elif w.directoryEntityID in [coll['id'] for coll in bbmri_cohort_dna_bbcoll]:
                warningContainer.newWarning(w)

if not args.nostdout:
    log.info("Outputting warnings on stdout")
    warningContainer.dumpWarnings()
if args.outputWEXLSX is not None:
    log.info("Outputting warnings in Excel file " + args.outputWEXLSX[0])
    warningContainer.dumpWarningsXLSX(args.outputWEXLSX, {}, {}, allNNs_sheet = True)

df, df_coll, df_collFactsSampleNumber = addColletion2Df(bbmri_cohort_coll, 'BBMRI_Cohort', 'Collection',df, df_coll, df_collFactsSampleNumber)
df, df_coll, df_collFactsSampleNumber = addColletion2Df(bbmri_cohort_dna_coll, 'BBMRI_Cohort_DNA', 'Collection',df, df_coll, df_collFactsSampleNumber)

df_bb  = pd.DataFrame(columns = ['Network','Entity','Country','Name','ID'])

df, df_bb = addBB2Df(bbmri_cohort_bb, 'BBMRI_Cohort', 'Biobank', df, df_bb)
df, df_bb = addBB2Df(bbmri_cohort_dna_bb, 'BBMRI_Cohort_DNA', 'Biobank', df, df_bb)
df, df_bb = addBB2Df(bbmri_cohort_bbcoll, 'BBMRI_Cohort', 'BiobankWithCollectionInNetwork', df, df_bb)
df, df_bb = addBB2Df(bbmri_cohort_dna_bbcoll, 'BBMRI_Cohort_DNA', 'BiobankWithCollectionInNetwork', df, df_bb)

# Prepare output
# Stats1
countCountries = df.groupby(aggregator).size().reset_index(name='Count')

columns_to_sum = ['nrSamplesFactTables','Count']
columns_to_group_by = ['Network','Entity','Country','CollWithSampleDonorProvided','CollWithFactsProvided','ErrorProvided','WarningProvided']

statsdf = countCountries.groupby(columns_to_group_by, as_index=False).agg({col: 'sum' for col in columns_to_sum})

#Stats2 = Only Collections and less columns
df_onlyColl = df[df['Entity'] == 'Collection']
df_lessCol = df_onlyColl[['Network','Entity','Country']]
statsdf2 = df_lessCol.groupby(['Network','Entity','Country']).size().reset_index(name='Count')

bbmriCohortFactSheetCollections = (
    bbmri_cohort_coll
    + bbmri_cohort_dna_coll
    + bbmri_cohort_bbcoll
    + bbmri_cohort_dna_bbcoll
)

if not args.nostdout:
    print_fact_sheet_summary(
        bbmriCohortFactSheetCollections,
        dir,
        allow_no_star_fact_sums=args.allow_no_star_fact_sums,
    )

outputExcelBiobanksCollections(
    args.outputXLSX[0],
    df_bb,
    "Biobanks",
    df_coll,
    "Collections",
    statsdf2,
    "Stats",
    statsdf,
    "StatsDetailed",
    df_collFactsSampleNumber,
    "NumberOfSamplesFactTable",
    build_fact_sheet_xlsx_tables(
        bbmriCohortFactSheetCollections,
        dir,
        allow_no_star_fact_sums=args.allow_no_star_fact_sums,
    ),
)
