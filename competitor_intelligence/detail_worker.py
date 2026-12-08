"""Separate interpreter avoids collisions between the two core packages."""
import sys
from pathlib import Path
# Keep all research offline, even if a future dashboard loader adds network calls.
def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):
        raise RuntimeError('Network disabled for CMI bid drill-down')
sys.addaudithook(guard)
from bid_detail import expand
if __name__=='__main__':
    root=Path(sys.argv[1]).resolve();sys.path.insert(0,str(root))
    from core import data
    b,_,_=data.get()
    expand(b).to_csv(sys.argv[2],index=False)
