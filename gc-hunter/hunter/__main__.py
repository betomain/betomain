"""Uso:
  python -m hunter web                 # painel (http://127.0.0.1:5555); manual por padrão
  python -m hunter train [site]        # aprende o que a empresa vende
  python -m hunter discover [n] [foco] # procura startups agora
  python -m hunter cycle               # roda um ciclo e sai
  python -m hunter run                 # só o agente, sem painel, a cada 15 min (até Ctrl+C)
"""
import sys

from . import agent, db, profile, prospect


def main(argv: list[str]):
    db.init()
    cmd = argv[0] if argv else "web"
    if cmd == "web":
        import uvicorn
        uvicorn.run("hunter.web:app", host="127.0.0.1", port=5555)
    elif cmd == "train":
        p = profile.train(argv[1] if len(argv) > 1 else None)
        print(profile.as_text(p))
    elif cmd == "discover":
        n = int(argv[1]) if len(argv) > 1 else None
        prospect.discover(n, " ".join(argv[2:]))
    elif cmd == "cycle":
        agent.cycle()
    elif cmd == "run":
        agent.run_forever(force=True)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
