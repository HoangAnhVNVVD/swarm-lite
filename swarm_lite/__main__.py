"""Allow `python -m swarm_lite ...` execution."""
from .swarm import main

if __name__ == "__main__":
    raise SystemExit(main())
