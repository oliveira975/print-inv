import os
import sys

from streamlit.web import cli as stcli

import zebra_core


def main():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    app = os.path.join(base, "app.py")
    sys.argv = [
        "streamlit",
        "run",
        app,
        "--global.developmentMode=false",
        "--server.headless=false",
        "--browser.gatherUsageStats=false",
        "--client.toolbarMode=viewer",
        "--server.fileWatcherType=none",
    ]
    print("Impressão INV em execução. Feche esta janela para encerrar.")
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
