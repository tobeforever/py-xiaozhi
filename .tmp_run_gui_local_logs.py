import runpy
import sys
from pathlib import Path

from src.logging.log_config import LoggingConfigManager

log_dir = Path(r'E:\01-水质产品线\04-工具软件\01-xiaozhi\02-client\py-xiaozhi\.runtime-logs')
log_dir.mkdir(parents=True, exist_ok=True)
LoggingConfigManager.get_instance().update_config(log_dir=log_dir)

sys.argv = ['main.py', '--mode', 'gui', '--protocol', 'websocket']
runpy.run_path('main.py', run_name='__main__')