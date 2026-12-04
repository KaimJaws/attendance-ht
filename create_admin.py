import os
import sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'attendanceHT.settings')
django.setup()

from django.core.management import call_command

if __name__ == '__main__':
    call_command('create_admin', *sys.argv[1:])
