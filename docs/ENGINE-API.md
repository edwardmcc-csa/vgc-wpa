# The engine's local API (#6)

One door to the replay review and the turn advice. A request and every answer are plain JSON, so a page, an app or a script can use the engine without knowing its insides. The numbers are those of `wpa.replay` and `wpa.advise`, unchanged.

It is a Python object in one process. It opens no port, sends nothing anywhere and costs nothing. A page or phone app will need a server in front of it; that is for the ticket that needs one (#8).

## Try it

    .venv\Scripts\python -m wpa.engine_api GAME.json --player NAME --turn 3 --out advice.json
    .venv\Scripts\python -m wpa.engine_api GAME.json --player NAME --out review.json

`GAME.json` is a saved Showdown replay. The first takes about half a minute, the second about 8 minutes for an 11-turn game.

## The request

| Field | | |
|---|---|---|
| kind | needed | `replay` (the whole game) or `advice` (one turn) |
| replay | needed | the text of the replay, saved page or log; not a link or a path |
| player | needed | whose game it is, by Showdown name |
| turn | for `advice` | from 1 on |
| team | | the player's team paste, including games with open sheets; defaults to local my_team.txt |
| recording | | optional reconstructed local recording JSON for the same game; verified own HP counters |
| hidden | | true: as if the other team sheet had not been shown |

An unknown field is refused, not ignored. Advice for a turn reads the log up to that turn's start. The one thing it takes from the rest of the game is which four Pokemon the player brought, because the player knew that.

## The jobs

`Engine().submit(request)` answers at once with a job; `status(job)`, `wait(job, seconds)` and `cancel(job)` give the same answer later.

| Status | Means | Next |
|---|---|---|
| refused | the request was wrong; no work was done | |
| queued | waits for the job before it | running, cancelled |
| running | being worked on; can't be cancelled | complete, failed |
| complete | `result` is filled | |
| failed | `error` is filled; asking again tries again | |
| cancelled | dropped while it waited | |

- One job at a time. The models are loaded once for the whole process, and two games side by side would share them.
- At most 20 jobs wait; the next is refused with `busy`.
- The same request to the same engine is the same job, so asking twice costs nothing.
- Jobs live in memory and are gone when the program stops. There is no time limit on a job.

## The answer

`schema` (`vgc-engine-1`), `job`, `kind`, `game`, `status`, `engine`, `error`, `result`.

`engine` says what answered, read from the files and never typed: `models` (a digest of the models, usage statistics and damage calculator), `commit`, and `changed_code` (a digest of code files that differ from the commit, or null). If any of it changes while a job runs, the job fails with `engine_changed` rather than give an answer from two versions.

`result` for `advice`: the win chance now, after a typical choice, and after every choice, best first; and the opponent's likely replies. For `replay`: `records`, `totals`, `biggest` and `costliest`, as in the replay report. A number that could not be worked out is null.

`error` has a `code` and a `message` in words. The codes are in `wpa.engine_api.CODES`. A crash gives `engine_error` and the kind of failure only; the details, which can hold paths, go to the program's own log.

When private stat evidence is supplied, the answer includes owner-only `own_stats_notes` describing the sources and mismatches. See [VGC-100](VGC-100-OWN-STATS.md).

Answers hold team details and the game's id. Keep them local.
