import argparse
from pathlib import Path

from .config import PROJECT, Config
from .controller import execute


def main():
    cli = argparse.ArgumentParser(description="MissFirst offline experiment replay")
    cli.add_argument("--input", type=Path, default=PROJECT/"examples"/"demo.json")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    output = args.output or PROJECT/"local"/args.input.stem
    result = execute(Config(args.input,output))
    print(f"{len(result['endpoints'])} runs, {len(result['checkpoints'])} checkpoints")
    print(output/"README.md")


if __name__ == "__main__":
    main()
