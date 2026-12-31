"""Experimental intervention. Run in an isolated study copy BEFORE evaluating it."""
from pathlib import Path
src=Path('temporary.py')
assert Path('shifts31.py').is_file() and src.is_file()
original=src.read_text(encoding='utf-8')
hook='        stats.update(starts=starts)'
assert original.count(hook)==1
edit=original.replace(hook,"""        if plan is None:
            from shifts31 import window
            starts,trial=window(self.blocks,self.caps,starts,3)
            stats.update(replay(self.blocks,self.caps,starts))
            stats.update(last_release=trial['release'],shift=trial)
        stats.update(starts=starts)""")
edit=edit.replace('It minimizes total completion days among on-time plans',
    "A final integer search allowed each lift to move up to three days in either direction "
    "with the final activity and stock return capped at the original dates. "
    "The sum of completion days went from {stats['shift']['old']} to {stats['shift']['new']}. "
    "This search targets total completion days among on-time plans")
compile(edit,'temporary.py','exec')
src.write_text(edit,encoding='utf-8',newline='\n')
