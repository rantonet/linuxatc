#!/bin/bash
cd /opt/linuxatc
PYTHONPATH=/opt/linuxatc .venv/bin/python -m linuxatc.main "$@"
