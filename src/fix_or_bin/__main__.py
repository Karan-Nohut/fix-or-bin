import logging
import sys

from fix_or_bin.cli import main

logging.basicConfig(format="%(levelname)s: %(message)s")
sys.exit(main())
