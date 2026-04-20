import logging

# Set up console and file logger for each file that emits logs
for log_type in ['log_porter', 'azure_client', 'transformers', 'api_client', 'app', 'atlas_client', 'processor',
                 'tracking', 'discover_app', 'topo_discover', 'orm', 'scheduler', 'zh_app', 'zombie_hunter']:
    logger = logging.getLogger(log_type)
    logger.setLevel(logging.INFO)
    fh = logging.FileHandler('lp.log')
    fmt = logging.Formatter('%(asctime)s: %(levelname)-8s: %(name)-12s :: %(message)s')
    fh.setFormatter(fmt)
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)
    logger.addHandler(fh)

logger.info('Initialized logging')
