import os
import time
import logging
from memory_engine.adapters.telemetry import setup
from memory_engine.interfaces.bootstrap import build_service

def main():
    setup()
    service=build_service()
    interval=max(10,int(os.getenv('MEMORY_WORKER_INTERVAL','60')))
    while True:
        for scope,entity in service.storage.entities():
            try: service.consolidate(scope,entity)
            except Exception: logging.getLogger('memory_engine').error('consolidation_failed')
        time.sleep(interval)

if __name__=='__main__': main()
