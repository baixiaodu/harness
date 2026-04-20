# Ralph Guardian Heartbeat

Run `bash .ralph/ralph-guardian.sh` to check all Ralph sessions.
If any session is dead with status=running/recovering, auto-resume it.

## Tasks

1. Run `bash .ralph/ralph-guardian.sh` from workspace root
2. If output shows no dead sessions → `HEARTBEAT_OK`
3. If resume triggered → log project name, session, reason
4. Append summary to `memory/YYYY-MM-DD.md`

## Reporting

- No dead sessions: `HEARTBEAT_OK`
- Session resumed: project name + session + reason
- Session unrecoverable: project name + failure count
