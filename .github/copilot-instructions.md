# Instructions for GitHub Copilot (and any coding agent) on orbitals-together

You are taking over the Orbitals port. Read, in this order, before changing anything:

1. [AGENTS.md](../AGENTS.md): the hard rules (no CPU or GPU emulation, nothing of the game in git, licenses, console
   defaults, fix rather than disable) and how to test without the game.
2. [CONTRIBUTING.md](../CONTRIBUTING.md): commits, pull requests, READMEs.
3. [docs/roadmap.md](../docs/roadmap.md): where the game is and the open problems, most blocking first.
4. [docs/shaders.md](../docs/shaders.md): how Orbitals' programs reach SPIR-V, the colony's frame pass by pass, what
   was found.
5. [docs/workflow.md](../docs/workflow.md): how to work with the player's machine, the tools, exchanging data.

## The project in one paragraph

A static recompilation of Orbitals Deluxe Edition (Switch 2) for Windows: the game's AArch64 code is lifted to C
(`recomp/`), the runtime replaces the console's SDK and NVN2 graphics over Vulkan (`runtime/`), and the game's SM86
shaders are translated to SPIR-V (`sm86/`). The game runs from boot to its first level (the colony, split screen) at
30 fps. Lichii (`sinedgiveaways/tool`, an Eden fork) is only a measuring tool for what the console does.

## Where the work is

- Since 25/11/2026 the work is committed and pushed directly on `orbitals-port` (the default branch); earlier work was
  on `diag/frame-history-trace` (PR #6). Never merge or force-push without the owner. Where a `gitlab` remote is
  configured, push the GitLab copy too.
- A push builds Windows (`Build Windows`) and runs `Tests`. Give the owner the run link
  (`gh api "repos/sinedgiveaways/pmocer-latibro/actions/runs?branch=orbitals-port&per_page=6"`, `.name=="Build
  Windows"`). Builds for the owner are named `kiro-...`: artifact `kiro-orbitals-together-exe` when only the runtime
  changes, the whole `kiro-orbitals-together-windows-x64` package and a setup run when the translator changes.
- `orbitals-frame-report.exe` (workflow `frame_report.exe`) names the game's functions on the owner's machine; the
  sandbox has no ExeFS, so `tools/analisis/q.py` does not work there (docs/workflow.md).

## The owner's objective (02/12/2026)

**Every zone runs at 30 fps, and at 60 fps as an option, with no problem and no graphical defect left.** Everything
else serves this. The tools: the checkpoint tour (`tools/run/tour.py`, run on the owner's machine: a screenshot and the
fps at each of the 118 checkpoints, `tour/tour.html`, `tour/gpu.csv`), `ORBITALS_PRESENT_INTERVAL=1` and
`ORBITALS_ENGINE_INI` for 60 fps. State and measurements: roadmap section 4 (frame rate) and the dated tour paragraphs
at the end of section 6.8. The game folder is now `C:\Users\mco2v\Downloads\orbitals-together\` and the exe
`orbitals-together.exe`.

## Current work and handoff (02/12/2026, evening)

Two tracks, both for the owner's objective above. Numbers and run ids are in roadmap section 4; this is the summary.

**LAB STOPPED (02/12/2026):** the owner removed the self-hosted runner (`NEWDENIS`) from his PC; orbitals-lab has
no runner, so a dispatch only waits in the queue. Do not start lab runs unless the owner sets a runner up again.
His game folder keeps build `b4c6379` and his save of 30/11 (the new-game one is `AutoSave.newgame`). The 30 fps
tour stopped after part 3 of 8 (stops 0-29); parts 4-8 are `tour30_spin_4..8.txt`.

**THE VERTICAL COLOURED BANDS ARE THE GAME'S OWN EFFECT, NOT A DEFECT (02/12/2026, owner's console reference, YouTube
DjD22KTE3po, Switch 2):** the departure cutscene's flight ("On part enfin en expédition", before 17:49) shows them over
the whole screen with black rock silhouettes, as ours; in FirstArrival (17:49-18:10) they stand behind the rocks at
the side of the view, as ours. Do not hunt them again. The notes below on "streaks" are kept for the diagnostics
they added (`ORBITALS_WRITE_WATCH=cs-all`, `watch_diverge`, mirror upload events, lab `startat`), all off by default.

**Streaks are not a regression (02/12/2026):** with the cameras turning (`tour.py --spin 3`) FirstArrival streaks
with `wb_order = 0` (run 46802084131, build `b4c6379`) and with the build of `fd6c046` itself (run 46803351947,
lab step `startat` writes the checkpoint since that build has no ctl `checkpoint`). The 29/11 notes of the
Orbitals-Together repo (roadmap: `fd6c046` "plus de traînées"; `memory = import` and `wb_merge = none` without
streaks) were made with a still or slow camera. With turning cameras (`spin_08.txt`, build `b4c6379`):
`memory = import` (run 46805021800, 16.9 fps) still streaks, so the VRAM mirror and its write-backs are not the
cause; `wb_merge = none` (run 46804549002) is far worse (large flat coloured quads over both views). Next: the
translation of the particle programs (spawn cs 7be4efdf1fd1cd3a, sprites vs c7b43b7f3893e0b5 / fs f620a9ab984a4550);
note that in these runs player 1's view (turning about the vertical axis) streaks and player 2's (horizontal) not.

**Streaks, write-back ordering and stale guest bytes ruled out for the watched ranges (02/12/2026, run 46800797686,
build `bdbe774`, `upload_watch_08.txt`):** write-backs run in fence order on the completion thread and the submit
catchup waits for them (`fence_wait_impl` waits on `done`, advanced after the callbacks), so an older write-back
cannot land after a newer one. The new events (`watch_diverge`, mirror uploads by reason) over the 4 watched spawn
ranges: no write-back leaves guest bytes different from the GPU's, 8 uploads of CPU-written pages at frame 2769
only, no flush upload; the streaks are on the screenshots all the same. The 4-range limit (`vk_mem_watch_add`)
may miss the emitters that streak. The run's `cswatch: 242 count slots turned into float bits` lines are a false
alarm: `csw_check` (vk_dump_buf.c) takes the watched program's first storage texel buffer as the count buffer,
right for DrawIndirectArgsGen (26/11, `91b4a8a`, `f307f06`) but for the spawn program 7be4efdf it is a particle
buffer, where floats are normal. Still true: the garbage is there with `memory = import` too (run 46756471586), so
the mirror and its write-backs are not the cause.

**Streaks, who writes the spawn buffers (02/12/2026, run 46798035164, build `df256eb`, `wwatch_spawn_08.txt`,
`shadow_watch_cs = 7be4efdf1fd1cd3a;write_watch = cs-all`, FirstArrival at 30 fps):** 64 storage ranges of the spawn
dispatch watched. Writes inside them: 489 by the runtime's `merge_back` (vk_mem_merge.c:199, the GPU-to-guest byte
merge of the mirror write-backs, memcpy from `orbitals-together.exe+0xeb453`), 24 by a memcpy with no code caller
on the stack top, 1 by `ret_x` (host.h:83, an SDK host call). The game's own code (orbitalgame.dll+0x1893418a) only
writes beside the ranges on shared pages. So the bytes that replace the spawn's zeros come from the runtime's
write-back, not the game: next, check whether a write-back of an older GPU frame lands after a newer one.

**F1 checkpoint row (02/12/2026), works, confirmed by the owner:** it seemed broken because the owner's AutoSave had
become a new game (no `GlobalFlagTags`, no `GlobalFlags.ShipIntroCompleted`): Continue then plays the game's opening
whatever `LastCheckpointName` says, though the log shows it written and read. The lab put back his save of 30/11
(`AutoSave.bak`, three story flags; the new-game one kept as `AutoSave.newgame`, `restore_save_3011.txt`). Way that
works: Continue into a level, F1 > Avancé > Diagnostic, pick the point, "Mettre le point dans la sauvegarde", back to
the title screen through the pause menu, Continue (the game reads the save again only on the way back from a level).
Lab steps added for this: `listdir`, `copyfile`, `setini`, `delini`.

**30 fps tour, part 3 of 8 (02/12/2026, build `b4c6379`, run 46882973065, `tour30_spin_3.txt`; an earlier start
without Steam, so without player 2's pad, was cancelled):** stops 20-29: FromMusicHulk 29.7,
CompleteColourAndMusic 16.5, GravityHulk_Entrance 29.6, HoverBoardStart 29.9, HoverBoardEnd 30.0, GravityHulk_2D
25.2 (all black, 4 shots), GravityHulk_2D_End 25.7 (black background, grey characters, grey vertical lines),
Second Arrival 27.9, SettlementExterior_PostDMC 27.3, SettlementInterior_PostDMC 29.9. HoverBoardStart's objective
is in English ("FIND THE REACTOR CASSETTE") where every other one is French: ask the owner.

**30 fps tour, part 2 of 8 (02/12/2026, build `b4c6379`, run 46807160834, `tour30_spin_2.txt`):** frame rate over
10 s with the cameras turning, stops 10-19: Merchant Completed 29.3, DMCAfterMerchant 15.9, DMC 17.2, EnteredDMC
19.3, ColourHulk_Entrance 29.8, CompleteBlueArea 28.1, CompleteGreenArea 29.9, CompleteRedArea 12.3,
FromColourHulk 28.8, CheckPoint_MusicHulk 28.4. Screenshots look clean; DMCAfterMerchant still shows no asteroid
core where DMC (stop 12) has it (known since 02/12, already so at 30 fps).

**30 fps tour, part 1 of 8 (02/12/2026, build `b4c6379`, run 46785669269, `tour30_spin_1.txt`, `tour.py --spin 3`):**
console settings, both cameras turning. Frame rate over 10 s, stops 0-9: 23.3, 29.6, 8.7 (cutscene), 29.8, 11.2,
26.3, 19.0, 10.0, 25.0, 24.4. **The vertical coloured streaks are there at 30 fps too** (full screen at stop 3
PostCutscene02 and while the cameras turn at stop 4 FirstArrival): the "60 fps only" reading below was wrong (that
30 fps run had a still camera and `present_interval = 1`). Seen, ask the owner if they are the game's: red jagged
outlines around the characters at stop 5, orange diagonal lines in player 2's view at stop 1.

**Striped asteroid back, 02/12/2026, fixed and confirmed by the owner:** with build `7d87bc4` at 30 fps the
asteroid stripes of `e30dd58` came back; `d915454` (`unwritten_upload`) gave never-written textures their storage's
bytes, and that storage holds another texture's texels. `75dbf54` (sampled bindings only) was not enough: the
512x512 r8 texture alone draws the stripes. `b4c6379` leaves them at zero by default (`unwritten_upload = 1` to
compare); SettlementExterior_PostDMC still 29.9 fps (run 46783928419). Build Windows run 46783212644 is installed in
the owner's folder and his `orbitals.ini` has no `unwritten_upload` line. Where that texture's real content comes
from is open. The lab's `setini`/`delini` scenario steps change his `orbitals.ini` for good.

**Owner's decision (01/12/2026, late night): 60 fps is parked; all zone tests run at 30 fps (console settings,
no `ini_extra`).** FirstArrival compared on the same build (`ab_import_08.txt`, build run 46721048362): at 30 fps
(run 46772413784, 29.3 fps) the light bands stay in the gap between the rocks, behind the scenery, as the game's
own effect; at 60 fps (run 46773131762, 53.4 fps) they fill the screen, in front of the rocks, and the scenery is
gone. The streaks are a 60 fps defect (CPU further ahead of the GPU). Do not work on 60 fps unless the owner asks.
The defects found in the 60 fps story tour (run 46733455709) are checked again at 30 fps with
`tour_story30_1.txt` (stops 0 to 15).

**Before (01/12/2026, night):** FirstArrival's streaks come from garbage in Niagara particle columns that the spawn
dispatch `cs 7be4efdf1fd1cd3a` only copies forward; still there with `memory = import` (not the mirror). Next run:
`huge_spawn_08.txt` with `shadow_watch_cs = 7be4efdf1fd1cd3a;shadow_watch_cs_huge = 1` (build of `4181995` or
later) to catch the first frame with garbage. The tour's waits on the log and the B hold to skip cutscenes (`016de6e`..`112d673`) were reverted in `d48af33`: at 30 fps the first stop's second pass never left the level. The zeros the spawn dispatch writes come back a frame later as bytes the CPU wrote (cswatch copies, run 46764461844): the game reuses that memory while the GPU still uses it; see roadmap section 4. `ORBITALS_WB_STALE` (`0749fac`) changed nothing and was reverted (`3ad69f5`).

### 1. 60 fps: the cap is the submit catchup, and turning it off hangs the GPU

- `ORBITALS_PRESENT_INTERVAL=1` (`present_interval = 1`) forces 60 Hz whatever the game asks (`nvn_api_obj.c`,
  `9cbc368`, `f393c60`). It works; it is not enough.
- In the zone (EnteredDMC) the game stays at 30 fps: a profile of its render thread (`prof_win.py`, run 46608730984)
  puts 75 % of it in `nvnQueueSubmitCommands` -> `fence_wait_impl`, the `ORBITALS_SUBMIT_CATCHUP` wait (every submit
  waits for its replay and GPU work, `nvn_api_core.c`). The earlier "60 fps stable" (run 46601579277) was measured on
  the character choice screen and is wrong.
- Measured at EnteredDMC with `present_interval = 1`: catchup on 31.5 ms a frame (30 fps, no hang);
  `submit_catchup = report` 25.5 ms (39 fps, no hang in 3 min); `submit_catchup = 0` 18.4-19.6 ms (50-54 fps) but the
  **GPU hangs in 4 runs out of 4**, about 90 s into the zone (frames 6582-7214), then Unreal aborts
  ("GameThread timed out waiting for RenderThread") or the device is lost. The white-blue particle bursts near
  enemies are the game's own effect (owner), not a defect.
- Where it hangs (`gpu_crumbs_draw = 1`; the breadcrumb ring is 65536 since `e1901cd`): a run of indirect draws of
  `vs 02b97bd4 fs e4950ba9` (`DrawArraysIndirect`, at most 1), then a direct 18-vertex draw `vs 4ba704d0 fs 9a847514`.
  `ind_read = 02b97bd4` (run 46656635402): the GPU always read 1 instance, first 0; the game was 6 submits ahead.
  `ind_snap = 1` (arguments copied at submit) did not stop it (run 46657624097) and logged nothing.
- **Cause found (run 46668178434, build `6c82cbf`):** the hung draws' arguments are GPU-written (Niagara's
  `DrawIndirectArgsGen`; the `IND_SNAP` census: 100 % "a GPU write may change") and held particle floats
  (`vc 6334 ic 4655`, `ic 0xbf800000`), written by the GPU two submits before. Reading: with the catchup off the CPU
  reads Niagara's GPU counters before the GPU has finished, allocates overlapping buffer ranges, and a dispatch writes
  particle data over draw arguments. Linux avoids it with read traps (`ORBITALS_EARLY_READ=3`, memory_early.c) and
  the catchup off; Windows has no read traps (`win32_mem.c` fault_veh handles writes only, `mem_trap_init` returns
  0). The owner approved the work (02/12/2026).
- **Done, to measure:** `b8be44b` (Build Windows run 46673172050): Windows' fault handler passes read faults to the
  hook, so the early-read watches (type 2) work there; read and base traps (types 1 and 3) still need
  `plat_mem_poke` (`mem_trap_poke`) and stay Linux only; `plat_mem_peek` returns 0 on Windows, so the runtime's own
  reads of a watched page release it. Off by default on Windows; `early_read = 3` turns it on and then the catchup
  defaults to off. **Test:** `hang_hunt.txt` with `present_interval = 1;early_read = 3;submit_catchup = ab;ab = 10;
  gpu_crumbs_draw = 1`: A = watches without catchup, B = catchup; `tools/run/ab.py` on the log, and no
  `has not finished submission` in the A blocks. Look at the `mem: early reads at frame` lines (waits, runtime
  touches). If A holds 50+ fps with no hang over several runs: make `early_read = 3` the Windows default.
- **Results (02/12/2026, evening):** run 46682251977 (`early_read = 3`, A/B on the catchup) watched **0 pages**
  (no early read, no wait) yet gave 57 fps; it and 46684140409 (`shadow_cpu_wins = 1`, 59.8 fps) ran in
  GravityHulk_HoverBoardEnd, not EnteredDMC (first-stop checkpoint race, fixed in `tour.py` `c48ebeb`). At
  EnteredDMC `submit_catchup = 0;shadow_cpu_wins = 1` hung the same way (46685907051). **Next:** find why the
  watches set nothing in mirror mode (`mem_early_watch` needs `gpu_wrote[page]` with `EARLY_READ=3`; check that
  `vk_mem_gpu_pending` feeds it outside shadow mode, and the `done` skip rule), then rerun the A/B at EnteredDMC.
- **Early-read result (02/12/2026, late):** `early_read = 2` + `early_read_counters` (`6eb5277`, build run
  46692754920) does not stop the hang (run 46694002243 hung in a B block). Catchup off hung in 6 of 7 runs at
  EnteredDMC; `submit_catchup = report` had none in its one run. The early-read tables cost ~8 GiB of commit on
  Windows (private bytes 18 GiB): make them lazy before any default. Next lead: the mirror's CPU -> GPU sync copying
  a CPU-stamped page over GPU-computed arguments before their write-back (roadmap section 4).
- **Cause found and fixed (`e8c5d9b`, build run 46697948756):** in mirror mode a merged write-back (shader stores
  into storage/texel buffers) is a CPU copy on the completion thread after the fence, while the next submission's
  mirror upload is a GPU copy from guest memory; without the catchup the upload ran first and put stale bytes over
  GPU-computed draw arguments. `ORBITALS_WB_ORDER` now covers the mirror (`vk_mem_wb_mirror_mark/upload`, a chunked
  page table). Run 46698869149: no hang in 4 min at EnteredDMC, 44.4 fps. **Next:** confirm with more runs, then cut
  the waits (only when the uploaded page overlaps the pending write-back's bytes, or merge the upload by bytes) to
  reach 60, then the 30/60 menu option (`present_interval` + `submit_catchup = 0`, 30 default).
- **State at the end of 02/12/2026:** with `e3648db` (Build Windows run 46702854084) the mirror defers the upload of
  pages whose merged write-back is still to come (`ORBITALS_WB_MIRROR=wait` keeps the wait of `e8c5d9b`). Catchup off
  at EnteredDMC: no hang in 3 runs of 4 min, normal screenshots, but 33-44 fps. Profiles: the replay thread is idle
  65 % (46705793695); the game's render thread is 56 % in `acquire_wait` and 24 % in the pacer (46707084462). The
  replay finishes each frame 5-6 ms later than without protection with the same CPU time (~180 ms/s off-CPU inside
  recording). **Next:** find that blocking (profile chains on a short window, or `ORBITALS_LOCK_PROF`), then cut it.
- **A/B of `wb_order` (run 46708815596, catchup off):** B - A = -0.34 ms (the protection costs nothing), 55.9 fps,
  median 16.67 ms, GPU 4.9 ms; but that run played the intro and the colony (a new game, see the save note), not
  EnteredDMC. Redo at EnteredDMC once the owner's save is back.
- **Latest (02/12/2026, night):** `f9b6543` (Build Windows run 46715675233) closes a hole in the deferred uploads (a
  held-back page now waits for the newest write-back over it; run 46714574915 had hung with the order on). Run
  46716565928 at EnteredDMC: no hang, 42 fps. The rest is the GPU idling into P3 (500-800 MHz half the run,
  `tour\gpu.csv` from `zone_gpu.txt`). **Next:** the owner sets NVIDIA "Power management mode: Prefer maximum
  performance" for orbitals-together.exe and the run is redone; if that gives 55-60 fps, set it from the runtime or the
  setup (NVAPI driver profile) and add the 30/60 fps option.
- **Done (owner):** max performance set: GPU at 2.6 GHz, still 43 fps (run 46719291060). The cap is `acquire_wait`
  waiting for the frame that replaced the image (the one just sent). `7d87bc4` adds `ORBITALS_ACQUIRE_OWN` (wait for the
  image's own frame instead); A/B it at EnteredDMC (`acquire_own = ab`) and check the screenshots for the dark tree.
- **Then (run 46724035446):** the replay spends ~20 % of its time in `GetWriteWatch` (mirror pre-snap 10.5 %,
  mirror_sync 6.5 %); the same queries cost 1.2-1.9 ms a frame earlier in the day and 9-10 ms in the last runs. Next:
  move the pre-snap off the replay thread and batch the queries; then redo the `acquire_own` A/B.
- **Result (run 46727610153):** that slowness was the machine's state: redone, `GetWriteWatch` 1.8 ms, **57.6 fps over
  240 s at EnteredDMC, no hang**, A/B `acquire_own` B - A = -0.40 ms. The 60 fps settings: `present_interval = 1`,
  `submit_catchup = 0` (needs `f9b6543`), NVIDIA "prefer maximum performance". Next: the tour of the 79 checkpoints
  with those settings (defects and slow zones), then the 30/60 menu option (30 = console default).
- **The tour in the story's order (02/12/2026):** the owner wants the story's order and left out 6 stops (a duplicate
  "Asteroid Fields - Second Arrival" and five cinematics): 73 stops. `tour.py --order` takes positions in the checkpoint
  list (no game name in git); orbitals-lab `tour_story60_1.txt` (37 stops) and `_2` (36) carry the order, with
  `present_interval = 1;submit_catchup = 0`. The story order was rebuilt from each checkpoint's level and the colony's
  Post* names (DMC, factory, frozen depths, secret garden, Togen); the order inside the hulks, the cargo ship and
  Togen's part 3 is a guess the owner may correct.
- Then: the 30/60 fps menu option (30 default, a row in `runtime/core/base/cfg.c`), and the tour at 60 fps.

### 2. Graphical defects: the 79-checkpoint tour at the console's settings

- Lab scenarios `tour_30fps_1.txt`, `_2` (stops 0-39, 40-78: `checkpoints.txt` has 79 once DEV and DEBUG are left out, not 118; `tour.py --start/--count`, `61d2b8f`),
  no `ini_extra`, about 85 minutes each (2.1 min a stop). Part 1 (run 46659070501) was cancelled at stop 15 of 40;
  stops 0-13 are in roadmap section 4, the rest goes through `tour_30fps_1b.txt` (stops 14-39). Dispatch the next part only when the previous
  one has finished (see the concurrency note below).
- Keep every screenshot: the owner reviews them for defects. Download the artifact (`lab-<run>`, 7 days), make
  1280x720 JPEGs into `/projects/sandbox/captures/<run>/` and a contact sheet, and show the owner the suspect ones.
  Never commit them (game pictures).

### orbitals-lab: how to use the owner's PC

- `sinedgiveaways/orbitals-lab`, workflow `run.yml` (id 436445414), self-hosted runner `NEWDENIS` (label
  `orbitals-pc`). The owner starts it with `C:\actions-runner\run.cmd`; check
  `gh api repos/sinedgiveaways/orbitals-lab/actions/runners` before dispatching.
- Dispatch: `gh api -X POST repos/sinedgiveaways/orbitals-lab/actions/workflows/436445414/dispatches --input -` with
  `{"ref":"main","inputs":{"scenario":...,"build_run":<Build Windows run id>,"ini_extra":"a = 1;b = 2","src_ref":"orbitals-port"}}`.
  `build_run` must be a pmocer-latibro `Build Windows` run with a `kiro-orbitals-together-exe` artifact (latest good:
  46654466365 = `e1901cd`). `tour.py` and its sequence come from `src_ref`, so tool changes need no build.
- **Several agent sessions may share the runner** (02/12/2026: another session pushed `3ad96d7` to orbitals-lab and
  queued run 46662907131 while a tour ran; both runs ended cancelled). Before dispatching, list the runs
  (`gh api "repos/sinedgiveaways/orbitals-lab/actions/runs?per_page=5"`) and `git pull` orbitals-lab; never cancel a
  run you did not start without asking the owner.
- **The owner's save (02/12/2026):** until orbitals-lab `10b506a` every lab run used the game folder's `profile`,
  which is the owner's own save (the game's default profile is the folder beside the exe), and the tour writes
  checkpoints into it. Run 46708815596 went into a new game and committed it there; the three previous commits are in
  `profile\save-backup\`. Runs now use a copy in the runner's temp folder.
- **One pending run only**: the concurrency group `orbitals-pc` cancels a pending run when another is queued
  (that is what cancelled 46598187980, 46579133302, ...). Dispatch, wait for `completed`, then dispatch the next.
- The tour needs **Steam running and both controllers on**: player 2 exists only with a second gamepad; without
  it the tour now stops with "no gamepad for player 2" (`284ed62`). The character choice moves then presses A
  fourteen times (`a902143`).
- `collect FILE` copies a game-folder file after the game has ended (`profile.bin` is written at quit; `049dd27`).
- Scenarios: `smoke`, `create_autosave`, `profile_60fps` (profile at EnteredDMC), `ab_zone` (in-run A/B and 10
  screenshots), `hang_hunt` (4 minutes in the zone, a screenshot every 30 s), `tour_60fps`, `tour_30fps_1`, `_1b`, `_2`.
- A/B: `ab = 10` and the switch set to `ab`, then `tools/run/ab.py` on the log (CONTRIBUTING: two runs prove nothing).
- Tools that work in the sandbox: `prof_win.py` with `--bin-dir` pointing at the downloaded exe (link
  `/usr/bin/llvm-symbolizer` and `llvm-objdump` into `build/win/llvm-mingw/bin/`); Pillow installs with
  `pip install --target /projects/sandbox/.pylib pillow` and `PYTHONPATH=/projects/sandbox/.pylib`.

## Older task (27/11/2026)

Read [roadmap 6.8](../docs/roadmap.md) first: it is the current state. In short:

1. **Online Play through Steam Remote Play Together** (current work): the owner chose that the game's Online Play
   entry opens Steam's invite list, and the friend then plays the local mode for 2 by streaming. Built in `5ba7f29`
   (run 45919377416) and waiting for the owner's test. Whether Orbitals' Online Play makes either trigger call (nifm's
   error applet, the account sign-in) is unknown: the log's `online:` lines will say. Details:
   [steam-remote-play-status.md](../docs/steam-remote-play-status.md).
2. Remote Play Together itself works with a friend (the owner's test, 27/11/2026).
3. With build `81c27bf` the owner reports everything fixed: the asteroid stripes (`e30dd58`), the freeze, the blue
   disc and the grey lines. The freeze came in 2 runs out of 5, so its diagnostic (`81c27bf`: the timeout asked and the
   waited object at an abort) stays until more runs confirm it.

## Older task (19/11/2026, kept for history)

The colony's environment is dark; Lichii shows it bright. The lighting shader (`d18042401d56bbea` in frame dumps)
reads a 3D r32ui light grid per half and skips cells equal to `0xffffffff`; both grids are all `0xffffffff`. At the
level's load, compute `a29340cb16aff1e1` clears them (it is Unreal's ClearUAV, not the fill). The real fill is another
writer, most likely through a buffer over the same memory (the grid's guest memory went from garbage to zeros with no
CPU write and no re-upload of the image). The current build, with `ORBITALS_TRACE_3D=1`, logs any dispatch whose
storage buffers or buffer textures reach a 3D image's memory (`vk: trace3d <hash> (its storage buffer ... reaches the
3D image at ...)`), with its bindings and uniform blocks, and writes its SPIR-V to `<game>/trace3d/`. Next: get that
log and folder, read the writer (spirv-cross `--vulkan-semantics`), and make buffer writes into a texture's storage
reach the image the lighting samples (runtime/gfx/vk/tex: the image re-read from the buffer's mirror after such a
write, or a buffer-to-image copy at use). Update (recomp51): no buffer writer found; the CPU rewrites the grids' pages with zeros
(re-uploads at frames 1580, 1606, 1635) and the ClearUAV compute writes ones, so nothing puts lights in them on our
side. Compare with Lichii's GPU trace of the same pass before going further (roadmap 1.1b). Details: roadmap 1.1b,
docs/shaders.md.

Other open items: two refused fragment programs (`tex_scr_urc_`), bright speckled patches on lamps, a crash at
`main+0x1759b20` reading 0x104 in about one start in three (roadmap 1.2), silent logos 2 and 3, black title and menu
backgrounds.

## Working with the owner

- The owner writes in French and runs the game on Windows 11 with an RTX 4080; answer in French.
- They have no Python of their own: commands use the package's `.\setup\python\python.exe` from the game folder,
  with forward slashes in paths.
- A translator change reaches them without a build:
  `Invoke-WebRequest https://raw.githubusercontent.com/sinedgiveaways/pmocer-latibro/<commit>/<path> -OutFile setup/src/<path>`.
  A runtime change needs a build: give them the Actions run link.
- They upload logs, frame dumps and recordings as `.7z` to the `analysis-data` release of `sinedgiveaways/tool`.
  Download each asset (`gh api -H "Accept: application/octet-stream" repos/sinedgiveaways/tool/releases/assets/<id>`)
  and delete it right after (`gh api -X DELETE repos/sinedgiveaways/tool/releases/assets/<id>`). Use the name `tool`,
  not the former `Lichii-tool`.
- Before each run you ask for, say what you expect and what each outcome would mean; one run per hypothesis.
- The owner finds many runs tedious: prefer one decisive test (a dump at the moment of the defect, a diagnostic that
  answers at the next occurrence) over several blind runs. They let the agent choose between the options it proposes.
- Delete each `analysis-data` asset once its analysis is finished, without asking.
- The owner's game folder is `C:\Users\mco2v\Downloads\orbitals-together\` (`exefs\`, `romfs\`, `aoc\`, `logs\`,
  `orbitals.ini`). A key of `orbitals.ini` is an `ORBITALS_*` switch without the prefix.

## Rules that are easy to break

- Nothing derived from the game in a commit: no SPIR-V, GLSL, disassembly, dumps, pictures of the game. Game code
  (`show.py`, disassembly) only goes into the chat.
- Every folder has a README listing its files; `tools/docs/check.py` must pass. Settings the player sees need a row in
  `runtime/core/base/cfg.c`; `docs/environment-variables.md` is generated by `tools/run/envs.py --markdown`.
- Conventional Commits in English; say in the commit body and the PR that the change was AI-assisted (the commits of
  November 2026 end with "AI-assisted (Kiro).").
- Comments say why, with the measurement or source; cite code taken from other projects (MIT/BSD/Apache/GPL-compatible
  only) in the code and in `docs/research.md`.
- Keep `docs/roadmap.md` and `docs/shaders.md` current when something is found or fixed.

## Public releases (the owner's order, 27/11/2026)

- Development and every test build stay on `sinedgiveaways/pmocer-latibro` (`orbitals-port`, artifacts `kiro-...`).
- Only builds the owner calls final are published, on the public repository **`sinedgiveaways/Orbitals-Together`**
  (renamed from the first, misspelled Obitals-Together on 27/11/2026; GitHub redirects the old name): a release per version tag (`v0.3.0` first), with the full Windows package
  (`orbitals-together-<version>-windows-x64.zip`) as its asset, step-by-step READMEs in English (`README.md`) and
  French (`README.fr.md`) (download, setup, local play, Remote Play Together, forking), and the full source of that tag
  so anyone can fork it (the tag's tree without `.kiro/` and this file; its `README.md` kept as `DEVELOPMENT.md`). Never publish there without the owner saying a build is final.
- To publish: on pmocer-latibro add the version's `CHANGELOG.md` section and `.rc` version, tag `vX.Y.Z`, push it,
  and have the owner test `Build Windows` on the tag (`.../build-windows.yml/dispatches -f ref=vX.Y.Z`). Then replace
  Orbitals-Together's tree with the tag's (`git archive vX.Y.Z`, without `.kiro/` and this file; `README.md` kept as
  `DEVELOPMENT.md`; its own `README.md`, `README.fr.md` with the new version and file name, and its `images/`, the
  owner's screenshots for the READMEs), commit on `main`, tag
  `vX.Y.Z` there, create the release (`gh api repos/sinedgiveaways/Orbitals-Together/releases -f tag_name=...`) and push
  the tag there: its **Publish release** workflow starts on the tag (do not dispatch it again: two runs race) and
  builds the zip from the tag and attaches it. The agent cannot upload release files itself (uploads.github.com is not reachable
  through its GitHub access). Put the zip's sha256 from the workflow log in the release notes. 0.3.0 was published so
  on 27/11/2026: https://github.com/sinedgiveaways/Orbitals-Together/releases/tag/v0.3.0. The launcher's update check
  points to Orbitals-Together; its bug links and the READMEs' issue link go to pmocer-latibro, where fixes are made.
