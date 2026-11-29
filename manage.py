#!/usr/bin/env python3
import os
import sys

if __name__ == '__main__':
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'flymen.test_settings' if len(sys.argv) > 1 and sys.argv[1] == 'test' else 'flymen.settings')
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
