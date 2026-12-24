import argparse
from pathlib import Path

from .config import Config
from .controller import experiment
from .report import save


def main():
    cli = argparse.ArgumentParser(description="Fixed-order synthetic stopping-time checks")
    cli.add_argument("--rounds",type=int,default=Config.rounds,help="samples per population")
    cli.add_argument("--seed",type=int,default=Config.seed)
    cli.add_argument("--output",type=Path,default=Config.output)
    cfg = Config(**vars(cli.parse_args()))
    rows = experiment(cfg.rounds,cfg.seed)
    size = save(cfg.output,rows)
    for row in rows:
        print("{population:14} n={rounds} mean={sample_mean:.6f} expected={expected:.6f} "
              "SE={standard_error:.6f}".format(**row))
    print(f"{cfg.output} ({size} bytes)")


if __name__ == "__main__":
    main()
