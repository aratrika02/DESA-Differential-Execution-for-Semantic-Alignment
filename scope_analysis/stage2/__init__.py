"""Stage 2: the observed scope of each patch, profiled independently.

Gold and candidate go through the same arm-blind function (`profile_patch`),
each inside its own firewall: no access to the other patch, the issue, or
Stage 1's outputs.  The profile is factual static evidence -- what was
edited, which contracts changed, what the edited code now does and under
which conditions, which shared state it touches, and what unchanged code may
observe it.  No drift verdict is produced here; that is Stage 3.
"""
