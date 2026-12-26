import sys

from .daemon import run

run(" ".join(sys.argv[1:]) or "start")
