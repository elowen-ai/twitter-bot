import sys

# Bots
from bots.v1 import Bot as BotV1

for arg in sys.argv:
    if arg.startswith('--v='):
        v = int(arg.split('=')[1])

if not 'v' in locals():
    v = 1

if v == 1:
    bot_v1 = BotV1()
    bot_v1.start()