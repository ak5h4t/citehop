"""Write requirements-ml.txt without torch, triton and the nvidia CUDA wheels (card #35).

    python scripts/cpu_requirements.py requirements-ml.txt > requirements-cpu.txt

The API image installs every other package from the hash-locked file, then torch from the
PyTorch CPU index, so a production image never pulls the 2 GB CUDA stack.
"""

import sys

DROP = ("torch", "triton")


def keep(name):
    return name not in DROP and not name.startswith("nvidia-")


def main(path):
    out, skipping = [], False
    for line in open(path, encoding="utf-8"):
        if line and not line[0].isspace() and not line.startswith("#"):
            name = line.split("==")[0].split(";")[0].strip().lower()
            skipping = not keep(name)
        if not skipping:
            out.append(line)
    sys.stdout.write("".join(out))


if __name__ == "__main__":
    main(sys.argv[1])
