# Roadmap

What is being worked on, in order of priority: Orbitals playable from boot (no crash, a picture as on the console),
then nothing hanging the GPU, then the frame rate. Updated 27/11/2026 (branch `orbitals-port`; the latest state is
[6.8](#68-état-au-27112026-branche-orbitals-port-build-courant-ec65fcb); how the work is done with a player's machine:
[workflow.md](workflow.md); the shaders: [shaders.md](shaders.md)).

All measurements below are from one machine: Windows 11, RTX 4080, NVIDIA 616.92, Orbitals Deluxe Edition 1.0.5
(program `040032B023CA4000`, main build `d6efcc0a51c1c792`) with its add-on, from a `.nup` package. The reference is
the same dump on [Lichii](https://github.com/sinedgiveaways/tool) (repository `sinedgiveaways/tool`, formerly
`Lichii-tool`; an Eden fork, used as a measuring tool only).

## Where the game is

- Boot, the three logos, the warning, the title, the main menu, the Deluxe add-on ("CONTENU BONUS DÉVERROUILLÉ",
  "GALERIE Deluxe"), the controller screen, the hero choice, the intro cutscenes and the first level (the colony, split
  screen) run, with sound and both controllers, at 30 fps. Since `92f4c8c` (18/11/2026) the colony draws: characters,
  environment, lights and HUD in both halves; the environment is still too dark (1.1b).
- Shaders: Orbitals' programs live in Unreal containers the setup does not read, so a run dumps every program it has
  no SPIR-V for into `<game>/spirv-dump` (default since `ffce7da`) and `tools/prepare/dumped_shaders.py` translates
  them. After a run into the colony: 753 programs dumped (cs 99, ps 488, vs 165, gs 1), 751 translated; the two left
  are pixel programs `93b54007c4699bde` and `e2d9a1f0ae647869` (`tex_scr_urc_`, 1.3).
- A whole `orbitals.log` can be summarised with `shader_analyzer.exe` ([log-analyzer.md](log-analyzer.md)): how the
  run ended, key threads, missing shaders, NVN sync call sites.
- Geometry stages are translated and run (`sm86/translate/glsl/geom.py`, 1.1). Tessellation is not (no Orbitals
  program has it so far; `vk_exec_draw.c` logs any program that does).

## 1. Open problems, most blocking first

### 1.1 The level's world drew black (fixed 18/11/2026)

recomp45 (`92f4c8c`): the colony draws in both split-screen halves. The causes, in the order they were fixed:

1. Texture handles OR'ed from two constant words through uniform registers were not traced (`d1807eb`): the
   G-buffer passes wrote black. Fixed, the G-buffer is right.
2. The colour-grading LUT (32x32x32 rgb10a2) is drawn as one instanced draw into 32 layers, and the layer comes from a
   **geometry stage** the pipelines left out: only layer 0 was written, and the tonemapper `3196324f4cfd42ac` graded
   every colour to black. Fixed by translating geometry programs (`7e1ef12`) and accepting their prepared files
   (`92f4c8c`).

Lessons for the next black frame: `ORBITALS_SKIP_PROGRAMS` changes what later passes read (skipping the composite
`238181b4` left a stale target, and the tonemapper then showed the characters), so it points at the pass whose
output matters, not at the faulty one. `ORBITALS_DUMP_FS=<hash>` with `ORBITALS_DUMP_FS_AFTER=<n>` follows one pass
and the chain after it, whatever the pass numbers (they move between runs); the first all-zero image names the pass.
Then read that pass's inputs (`images.txt`: a 3D LUT with a channel max of 0 is a missing layer).

What remains visible: the environment is much darker than on Lichii (1.1b); some patches are wrong (a translucent
panel drawn as a flat grey quad, grainy surfaces), not looked at yet.

How it was found, for the record:

Only the HUD, emissive glows and a few edges show in the first level; Lichii shows the colony lit.

- Measured: a frame dump of the level (`ORBITALS_DUMP=3900`, `images.txt`): the depth prepass is filled (geometry is
  placed), but the G-buffer passes write a base colour of 0 in R, G and B (alpha varies), normals of 0.5 everywhere and
  almost nothing in the other targets; the 8-target pass after them is all zero. The materials' pixel shaders run and
  output black.
- Ruled out: missing programs (674 of 687 translated, 14 still missing in that run), the graphics push constants the
  runtime drops (NVN2 keeps them in root table 0, read as constant bank 24, bank 17 after Eden's Ampere lowering:
  Lichii `src/video_core/engines/maxwell_3d.h`; `tools/shaders/c0_reads.py --banks` finds no Orbitals program reading
  bank 17 or 24, nor c0 below 0x110).
- Textures resolve (dump with `fd6ef01`), and since the handle tracking of `d1807eb` the G-buffer passes are right.
  `base_origin.py --keys` shows the handles come from two fixed c3 words OR'ed, with nothing in between.
- Since `d1807eb` translates it, pixel program `238181b409956cac` turns the whole level black again:
  `ORBITALS_SKIP_PROGRAMS=238181b409956cac` alone brings the characters back, skipping its near twin `9255edc18c6332c0`
  does not. `class_diff.py --keys 238181b409956cac,9255edc18c6332c0` finds no form unique to it.
- `.FMZ` is not the cause: the dump shows `fmz=FTZ` (flush denormals) on every FMUL/FFMA of both programs, never
  `.FMZ`. The translator handles `.FMZ` anyway (`fmzmul` / `fmzfma`, `9f9ea7a`; encoding bit 76 checked with nvdisasm).
- `238181b4` has no interpolated input, reads only `gl_FragCoord.xy` (`a[0x70]`, `a[0x74]`) and writes rt0: a
  full-screen pass. In the 4500 dump (recomp39) it matches SPIR-V `69b9eb2009c11c75`, the only fragment shader of
  that shape: passes 364 and 396 (one per split-screen half, viewports 0,0 and 800,0 of 800x900). It reads depth,
  four 1920x1080 bgra8 G-buffer targets, two 256x256 rgba16f tables and the scene colour `0xf49130000`, and writes
  `0xf795a0000`, which pass 426 (`3196324f4cfd42ac`) reads: the lighting composite everything after it shows.
  Skipping it leaves the characters because the later passes then read whatever `0xf795a0000` held.
- The next dump (recomp40, `ORBITALS_DUMP_PASSES=360-400`) missed it: pass numbers move between runs, the composite
  was at 498 and 531. It showed the chain: the base pass writes scene colour `0xf351f0000` (G-buffer pass t0); the
  clustered deferred lighting `d18042401d56bbea` (pass 497, light grid r32ui 20x20x100) reads it with the G-buffer and
  writes `0xf2df60000`; the composite `69b9eb2009c11c75` (238181b4) reads that and writes `0xf6e800000`. Its uniform
  blocks look sane (c4: viewport rectangles and inverse sizes 1/800, 1/900); the "not finite" rows 280-295 of c5
  hold integers (12, 17, all-ones), not floats.
- With `ORBITALS_DUMP_FS=d18042401d56bbea,69b9eb2009c11c75` (recomp41, passes 451/452 and 482/484): the composite is
  right. Its output matches its input, with no NaN. In both, the characters are lit and the environment is black.
  So 238181b4 is not what blackens the frame. Two faults remain: (a) the environment is already black in the clustered
  lighting output, so the cause is upstream (G-buffer of the environment, or the lighting itself); (b) the frame turns
  black somewhere after the composite: bloom (`03b151f849cc3f6f`, the 960x540 to 15x17 chain), the 1x1 computes
  `b1c0ee32fec29921` / `88cbd364b84c0669` (eye adaptation?), `3196324f4cfd42ac` (TAA?), `899b938acbed2d8a`, tonemap.
  Skipping 238181b4 leaves `0xf6d6f0000`/`0xf6e800000` stale, and that changes what this chain computes.
- With `ORBITALS_DUMP_FS=69b9eb2009c11c75` and `ORBITALS_DUMP_FS_AFTER=80` (recomp42): bloom and exposure are
  right (the 1x1 exposure is 1.0667, no NaN). The frame goes black at the tonemapper `3196324f4cfd42ac` (pass 600:
  input max 6.94, output all 0). It grades through a 32x32x32 rgb10a2 LUT (tex 699, then 3789 for the other half),
  drawn just before by `vs b05e3b1c71c467e5` / `fs 31a8a47efac993e5` as one instanced draw into 32 layers. Only
  slice 0 holds data (a red/green ramp); slices 1-31 are 0 (blue max 0). So most colours grade to black.
- That vertex shader uses `gl_InstanceIndex` and writes no layer (no `a[0x64]` AST; the translator would refuse it).
  The layer must come from a stage the runtime does not run: the pipelines take VS and FS only (`vk_pipeline.c`).
  `vk_exec_draw.c` now logs programs with a geometry or tessellation stage (`program N has a geometry stage`).
  recomp43: 10 programs have one, all the same 1024-byte program (`show.py`): Unreal's layer selector. Per vertex
  of a triangle it copies the position and generic 0 and writes generic 1.x (the instance index from the VS) to
  `a[0x64]`, the layer; SPH: triangle strip out, 3 vertices.
- Geometry stages are now translated (`sm86/translate/glsl/geom.py`, Ryujinx semantics: `ISBERD` passes the vertex
  index, `S2R SR_INVOCATION_INFO` is input vertices << 16) and run on triangle draws (`VkPipeState.gs`, monolithic
  pipelines, no libraries; a stage with resources is refused). Checked offline: the listing rebuilt as instructions
  translates, compiles and passes spirv-val. recomp44: translated on the player's machine (751/753), but the runtime
  refused its `.res.json` (`reflection_valid` did not know `"gs"`): "no prepared SPIR-V", fixed in `92f4c8c`.
  recomp45: 32 programs logged `has a geometry stage ...: run on its triangle draws`; the colony draws.
- Skipping 238181b4 hid this: the tonemapper then read stale data. The dark environment in the lighting output is a
  separate fault.

### 1.1b The environment is too dark

The frame chain of the colony (recomp40-42, per split-screen half; SPIR-V hashes as `passes.txt` shows them):

| Step | Shader | Reads | Writes |
|---|---|---|---|
| G-buffer (base pass) | material shaders | | scene colour (rgba16f, emissive), 7 targets (rgb10a2, bgra8, bgra8srgb) |
| Clustered deferred lighting | fs `d18042401d56bbea` | depth, G-buffer, scene colour, light grid (3D r32ui 20x20x100), 1024x1024x8 r8 volume | lit scene colour |
| Composite / reflections | fs `69b9eb2009c11c75` (program 238181b4) | depth, G-buffer, two 256x256 rgba16f tables, lit scene | composite |
| Bloom | fs `03b151f849cc3f6f` and the 960x540 to 15x17 chain | composite | bloom 480x270 |
| Exposure | cs `b1c0ee32fec29921`, `88cbd364b84c0669` | | 1x1 rgba32f (1.0667) |
| LUT | vs `b05e3b1c71c467e5`, gs (the layer selector), fs `31a8a47efac993e5` | | 32x32x32 rgb10a2 |
| Tonemap | fs `3196324f4cfd42ac` | composite, bloom, LUT, depth | rgba16f |

The lighting `d18042401d56bbea` already outputs a dark environment while the characters are lit (recomp41).
Candidates: the light grid (built by compute) or the lights' data, the environment's G-buffer, shadows, the 3D r8
volume.

recomp46 (dump of that pass, and a Lichii recording of the same walk): on Lichii the colony is bright (lit walls,
teal floor, blue lights); here it is dark everywhere but the characters. The lighting's uniform blocks look sane
(view matrices, c7 light parameters 0.5, 30, 1.2, 1000, 8000...). Both its volumes are **mirrored textures uploaded
from guest memory and never written by the GPU in the frame**: the light grid (3D r32ui 20x20x100, uploads 1, pages
not written since) and a 1024x1024x8 r8 volume (uploads 2). In recomp39 that grid read all 0xffffffff (every cell
"no light"). No copy, clear or storage binding in the frame touches its range. If the console fills it in a way the
runtime does not see (a GPU write left in VRAM, `ORBITALS_WB_UNSIZED=vram`, or CPU writes the page tracking misses),
the lighting would see no light anywhere.

The dump did not copy the volumes: a texture first sampled in a skipped pass was marked done and never copied again;
fixed (`drop_luts`). The pass line now also gives a 3D texture's guest memory as words (all ones, zero, other).
recomp47 (that dump with the fix): there are two grids, one per half (`0xfe7bd3000`, `0xfe7c95000`). Their images
are all `0xffffffff`; their guest memory is all zero. The lighting shader (`sh_d18042401d56bbea.spv` through
spirv-cross) fetches a cell with `texelFetch` and skips it when it reads `0xffffffff`, so it finds no light anywhere.
Its lights come from a read-only storage buffer (binding 4) indexed through the grid. The image's ones did not come
from guest memory (that would be zeros), and nothing writes the grids in the dumped frame: no copy, clear, storage
image or buffer range. `nvnTextureWriteTexels` is never called; `ClearTexture` and `CopyBufferToTexture` are.
recomp48 (`ORBITALS_TRACE_3D=1`): each grid is written by compute `a29340cb16aff1e1` (dispatch 5x5x25) through a
**storage image** descriptor, and sampled by the lighting through **another descriptor of the same memory**. The
texture cache keys images by address and descriptor, so these are two Vulkan images. An entry created next to a live
one copied its content once (`alias_copy` at creation, right after the compute's clear to all ones); after that the
compute's writes stayed in its own image, and a storage binding did not even count as a GPU write. The lighting read
"no light" in every cell.
Fixed (`vk_tex_alias.c alias_sync`): each entry carries the order of its newest content (GPU write, storage binding,
upload, alias copy); when an entry is used, a live alias with newer GPU content and the same shape is copied into it
at that point of the replay, and the slots of an address with aliases re-resolve after a write. An alias of another
shape is logged (`an alias of another shape got newer content`).
recomp49 (with the sync): still dark, and no sync ran (no `took a newer alias's content`). So the sampled grid is
most likely the compute's own image: one upload per grid, and the compute `a29340cb16aff1e1` runs at the level's
load (frame ~1680 in recomp48) and in no dumped frame. It then wrote "empty" everywhere: its input (the light list)
was empty or unreadable to it. The sync stays (it is right for aliases), but this is not that case. Also visible:
bright speckled patches on lamps and ceilings (volumetric light shafts?), not looked at yet.
**Next:** `ORBITALS_TRACE_3D=1` now also logs, for the first write of each 3D storage image, the dispatch's bindings
with its uniform blocks (`vk: trace3d <hash>: ...`) and writes its SPIR-V to `<game>/trace3d/`. Read the light grid
compute: where its lights come from (a storage buffer, its count in a uniform block) and why it finds none.
recomp50: `a29340cb16aff1e1` is only a **clear** (Unreal's ClearUAV): one uniform block, c4[0] = the value
(`0xffffffff` x4), c4[1] = the offset, c4[2] = the size (20, 20, 100); it stores the value into every cell of the
3D image. So the real fill comes after it, from another writer. The grid's guest memory went from garbage at its
upload to all zeros with no CPU write and no re-upload: the fill most likely writes the same memory **through a
buffer** (a storage buffer or buffer texture) that the 3D image never sees. **Next:** `ORBITALS_TRACE_3D=1` now also
logs any dispatch whose storage buffers or buffer textures reach the memory of a 3D image written before (`vk:
trace3d <hash> (its storage buffer ... reaches the 3D image at ...)`), with its bindings and SPIR-V. If that is the
fill, the fix is a buffer/image alias: buffer writes into a texture's storage must reach the image (or the image be
re-read from the buffer's mirror).
recomp51 (the buffer-writer trace): no dispatch reaches the colony grids' memory through a buffer; the hits logged
are other volumes (the range estimate, width x height x depth x 16 bytes, is wide). What the log does show for the two
grids (`0xfe8290000`, `0xfe8352000`): uploaded at frame 1579 (guest memory all zero), cleared to all ones by the
ClearUAV compute at 1580, then **uploaded again** at 1580, 1606 and 1635 from guest memory that is still all zero: the
CPU writes those pages (the re-uploads follow page writes) and writes zeros. A second texture id at the same address
(12177 against 13325) is sampled by compute `d62b11d7a6c6d9a3` (35x35x175 volumes, likely volumetric fog). So on our
side nobody puts lights in the grid: the CPU writes zeros, the GPU writes ones.
Two readings remain: (a) the game's CPU light culling finds no light (a runtime/SDK difference upstream, in game
code), or (b) the grid is not where Orbitals' colony light comes from and the cause is elsewhere (the storage buffer
of binding 4, c7, the r8 volume). **Next, decisive:** the same grids and the lighting pass's inputs on Lichii (its GPU
trace, `docs/nx2/gpu-trace.md` in `sinedgiveaways/tool`): if Lichii's grids hold light indices, (a); if they are empty
too, (b). (A storage image the shader stores into is marked GPU-owned now: `vk_texture_storage_bound_locked` goes
through `vk_texture_gpu_written`.)
recomp52-53 (`ORBITALS_TRACE_3D` with the record/replay source hash, `706a86a`): the volumetric lightmap's
indirection (rgba8ui 144x128x64 at `0xf88b70000`) is copied in whole from a valid source (record and replay hashes
equal). Level streaming then moves it twice with `FMoveWholeIndirectionTextureCS` (`cdf018b79a597e9c`, dispatch
36x32x16) into two new textures whose memory held brick staging data (first word `0xaf776183`, the word the base
pass's samples showed). The translation of that compute program had two bugs, both fixed in the translator:
- its bounds check `TXQ` on the destination `RWTexture3D` was declared as a `sampler2D` (TXQ names no dimension),
  so the depth read 1 and only slice z = 0 was written; the rest kept the staging bytes. A TXQ-only handle that is
  also an image now takes its size from `imageSize` (`glsl/tex.py txq`, `glsl/head.py`; 2 programs);
- `@P0 EXIT P2` dropped its second predicate (BRA's was handled, EXIT's not): every cell whose brick index is at or
  above the moved range exited unwritten (`glsl/thread.py exit`; 26 programs, among them the Lumen translucency
  radiance cache mark pixel shaders, `FClearIndirectArgBufferCS`, `FDenoiserSpatialCS` and the
  `FOrbPostProcessMaterialPS` of `PP_A90_Stage_2`).
Full retranslation: 23 176 of 23 432 valid as before; `flow_check.py` finds no difference on the changed programs.
Confirmed in game (build `905745a`, 25/11/2026): the colony is lit in both split-screen halves, walls, floor and
characters close to the console's. Left: blocky noise patches, bright white blocks on ceilings and light shafts, and
multicoloured blocks on some surfaces (a sofa), the speckles of 1.1 above.
The blocks are in the G-buffer already (base colour and normals), so a material texture is read wrong. Nearly every
BC material texture of the base pass is GPU-owned, and `ORBITALS_TRACE_STALE=1` (logs26, `b978be8`) listed 262
sampled textures whose storage the CPU rewrote after the GPU wrote them: BC mip chains (NVN formats 0x45 to 0x50, 8
to 12 levels) written by one copy (`build/orbitals-together+0xd821f`), the storage rewritten from its start. Mask `0fff`
of a 2048x2048 BC1 is exactly its level 0 (0x200000 of 0x2ab400 bytes): Unreal's mip streaming copies the old mips on
the GPU and writes the new large mip with the CPU, which the runtime dropped for a GPU-owned texture. Fixed in
`vk_tex_upload.c merge_cpu_writes` (`93b106b`): the sofa, the tree and the props were clean in logs27. But that first
rule (any level with a changed page) also took stale storage over GPU-written single-level textures, and the
ceiling turned to big saturated blocks, likely the volumetric lightmap's brick atlases. Narrowed: only mip chains, and
only a level whose every page carries a CPU-origin stamp since the GPU write (`vk_mem_cpu_rewrote_all`).
Confirmed in game (`880ffd3`, logs28): sofa, tree, props and ceiling without blocks; 16 merges logged (BC1 and other
chains, 1 to 5 levels each). Left: one asteroid outside the window with green and purple speckles, not looked at yet.
logs29 (`8a14c5c`, per-level page counts): no level of a mip chain is rewritten in part; the 189 `PARTIAL` lines are
all one page at a level's edge, shared with the neighbouring level or texture. The asteroid was clean in that run.
The speckles came back on part of the asteroid in logs76 (`97bc308`, 26/11/2026): a race, not a partial rewrite by the
game. The replay runs behind the game, so when it reaches the GPU copy of the old mips the streaming thread has
already written part of the new level 0; those pages get the copy's `gpu_gen`, the rest a newer stamp, and the level
is never "whole" for the merge. Now the copies name the level they write (`vk_texture_gpu_written_level`, `gpu_lv`),
and a level the GPU never wrote is the storage's: any CPU page since the last read (`wgen`) brings it over, and a
write-back leaves it alone. Renders, clears and storage images still mark every level (`6c1523e`). The speckles stayed
(logs77). logs80 (27/11/2026) found when: clean on the first visit, orange and black stripes on the asteroid's right
part after going back to the main menu and loading the save. The G-buffer's base colour holds them, so a texture of
the base pass samples another texture's texels. A texture finalized and initialized again at the same address with the
same descriptor takes back the released entry (`entry_of`), and its `gpu_lv` was the old texture's: the new
texture's CPU mips met the whole-level rule again. Now a revived entry's copy-named levels are cleared (`revived` in
vk_tex_alias.c; renders and alias copies kept). CI build, not run in game yet.
Against the reference video (`ORBITALS #01 - LE DÉPART`, 8:30-9:40, the same walk through the airlock, outside and
into the burning deck): the red alarm light is the game's, but (a) the fires are big yellow masses with stair-step
edges where the console draws small cel-shaded orange flames with smoke, and (b) the red rooms look washed out (pink
haze, lifted shadows) where the console's stay dark. **Next:** a dump of a fire through `ORBITALS_CTL`
(`dump DIR passes A-B`, new) to find its draws.
Checked against Liftoff v0.1.5 (`Dimi-Sama/OrbitalsPCRecomp`, AGPL-3.0: ideas only here, `GRAPHICS_ACCURACY.md`), whose
fires and smoke came back through two fixes: (1) compute shared memory sized from control+0x64 (Unreal's GPU radix sort
for Niagara particles uses 8 836 bytes, cut to 4 096 it sorted garbage); ours already reads it there (`compute_shape`:
upsweep 2 209 words, spine 1 241, downsweep 2 361, all four sort programs translated); (2) Niagara buffers read through
2D or 1D image declarations; ours gives 1D fetches a `samplerBuffer` twin, and the colony dump has no 2D declaration
bound to a buffer texture (every unresolved binding is a 1D one with its twin). Their third, `Volatile` shared accesses
for the sort's downsweep, concerns non-NVIDIA drivers only. logs29 logs no skipped draw, copy or layer.

### 1.2 A crash after the logos in about one run in three

`access violation ... reading address 0x104` in `f_7001759b20` (`main+0x1759b20`), Unreal's render graph popping an
element of an internal array (`main+0x1759d9c` loop, elements of 0xe8 and 0x40 bytes) and freeing its allocation
through `FMemory::Free` (`main+0xbf040`, a tail call to `GMalloc`'s vtable slot 0x50, which reads the thread's TLS).
The structure was corrupted earlier; the code reading it is right.

- Ruled out by A/B runs of 3-4 starts each: GPU write-backs (`ORBITALS_WB_MERGE=none`), asynchronous preemption
  (`ORBITALS_ASYNC_PREEMPT=0`), page freezing (`ORBITALS_FREEZE_IDLE=0`), the VRAM mirror (`ORBITALS_MEMORY=import`),
  and STLR ordered as a release store (fixed in `7b4a312`, a correct change, the crash stayed). The game library was
  checked rebuilt (its lifted code grew by 4 544 bytes).
- **Next:** the kernel's synchronization (`runtime/core/kernel/`: mutex arbitration, condition variables, events) for
  a path that lets two threads in at once; then the SDK functions the runtime replaces for threads and TLS.

### 1.3 Smaller visible differences

- The title and main menu backgrounds (nebula, starfield, menu art) are black, while their logos and text show.
- The "MAINTENIR (B) POUR PASSER" prompt is not drawn during cutscenes; holding B (Xbox B) does skip them.
- Logos 2 and 3 (Shapefarm, Kepler) are silent; on Lichii they have sound from about 10 to 18 s after start. Not
  investigated yet; the movie library (`nn::movie`, subsdk0) is initialized but no playback call shows in the logs.
- 2 programs are still refused by the translator, pixel programs `93b54007c4699bde` and `e2d9a1f0ae647869`:
  `tex_scr_urc_`, a texture handle in a uniform register not traced to a constant bank (likely a predicated UMOV or
  ULOP3 on the way; `tools/shaders/base_origin.py --tex` and `handle_trace.py` show the writes). Fixed since
  17/11/2026: `TLD4.AOFFI` (`d59d10a`), shared `ATOMS` and untraced `RED`/`ATOMG` bases through a run-time search
  (`1211e9c`), handles OR'ed through uniform registers (`d1807eb`), geometry programs (`7e1ef12`).
- The three boot logos are one Bink movie, `Orbitals/Content/Movies/Movie_Startup_Logos.bk2` (5.6 MB). An empty file
  served in its place (an overlay by hand, owner's test of 29/11/2026) takes the game straight to the warning screen,
  with no error. Option `ORBITALS_SKIP_LOGOS` (F1 > Menu > Skip the startup logos, off by default, at the next start;
  `sdk/fs/romfs.c`). Keep the logos in diagnostic runs of the 1.2 crash: it happens right after them.

## 2. Known trade-offs in the code

- Shader stores into storage buffers of unknown size (an address read from a uniform block) stay in the pool's VRAM
  mirror and are never copied to guest memory (`ORBITALS_WB_UNSIZED`, default `vram`): GPU work after them reads them,
  the CPU does not. Both ways back to guest memory failed (merged on the GPU: device lost; copied whole: corruption).
- Other shader stores go back merged by bytes on the CPU at the fence (`ORBITALS_WB_MERGE`, default 1). A merge in a
  compute shader lost the device inside its own dispatches four times; the cause was not found and that code is gone.
- Texel buffer views are cached (4096) and evicted least recently bound first.
- TXD's source order follows Ryujinx and is not checked against a picture yet (`sm86/translate/glsl/tex.py txd`).

## 3. Stability and memory

- Zero Vulkan validation errors (not measured on Orbitals yet; needs the Vulkan SDK on the player's machine).
- The NVN2 coverage: 171 procs listed and not implemented, 195 names without an implementation, out of 731 (from
  before the Orbitals runs; `tools/analisis/port_check.py`, `sdk_gaps.py`).

## 4. Frame rate

30 fps in the level with 2.6 GB a log interval compared by the merged write-back; no profile of Orbitals yet. The
replay thread's work found on the first game (recordings reused across frames, parallel recording) applies; its
numbers for Orbitals come from `tools/run/ab.py` runs (`ORBITALS_AB`).

**Les bandes verticales colorées sont un effet du jeu (02/12/2026, vidéo de référence console, YouTube
DjD22KTE3po) :** dans la cinématique du départ elles couvrent tout l'écran avec les rochers en silhouettes noires,
et dans FirstArrival elles restent derrière les rochers sur le côté, comme chez nous. Ce n'est pas un défaut.

**Astéroïde à rayures revenu (02/12/2026), corrigé et confirmé par le propriétaire :** build `7d87bc4`, 30 fps ;
propre avec `unwritten_upload = 0`. `75dbf54` (liaisons échantillonnées seulement) ne suffisait pas : la seule
texture 512x512 r8 remplie dessine les rayures, sa mémoire contient les texels d'une autre texture. `b4c6379` laisse
ces textures à zéro par défaut (`unwritten_upload = 1` pour comparer) ; SettlementExterior_PostDMC reste à 29,9 fps
(run 46783928419). D'où vient le vrai contenu de cette texture : ouvert.

**60 fps mis de côté (01/12/2026, décision du propriétaire) :** les tests des zones se font en 30 fps (réglages
console, sans `ini_extra`). FirstArrival sur le même build (`ab_import_08.txt`, build run 46721048362) : en 30 fps
(run 46772413784, 29,3 fps) les bandes de lumière restent entre les rochers, derrière le décor (effet du jeu) ; en
60 fps (run 46773131762, 53,4 fps) elles couvrent l'écran devant les rochers et le décor disparaît. Les traînées sont
un défaut du 60 fps (CPU plus en avance sur le GPU). Les défauts du tour 60 fps (run 46733455709) sont revus en 30 fps
(`tour_story30_1.txt`, arrêts 0 à 15).

**60 fps (02/12/2026, essai) :** le jeu demande l'intervalle de présentation 2 une seule fois au démarrage
(`main+0x1540268`), donc 30 fps comme sur la console ; l'animation des personnages est à 24 images/s par choix
artistique. Mesures à 30 fps à EnteredDMC : GPU 12 ms, replay 9 ms de CPU par image, sous les 16,7 ms d'une image à
60 fps ; le travail du jeu lui-même n'est pas mesuré (il attend la présentation). Option d'essai
`ORBITALS_PRESENT_INTERVAL=1` (`present_interval = 1`, nvn_api_obj.c) : le rythme et l'horloge de jeu suivent
l'intervalle 1, le jeu relit toujours son 2. Ce qu'on regarde : fps (frametime), `trace_tl` (qui tient l'image), et à
l'œil si le jeu va trop vite (logique liée aux images) ou si Unreal plafonne lui-même à 30.
Résultat (propriétaire, 02/12/2026) : toujours 30 fps, Unreal se plafonne lui-même. Option d'essai
`ORBITALS_ENGINE_INI=<fichier>` (romfs.c) : ce fichier du dossier du jeu servi comme
`rom:/Unreal Engine/Engine/Config/UserEngine.ini`, pour essayer les variables du moteur (`t.MaxFPS`,
`rhi.SyncInterval`, `bUseFixedFrameRate`, `bSmoothFrameRate`) sans manifeste d'overlay. `[ConsoleVariables]` passe
avant les device profiles dans l'ordre de priorité d'Unreal, `[SystemSettings]` après. Signe à lire dans le log : sans
plus de ligne `nvn: present interval 1 -> 2`, le moteur a pris `rhi.SyncInterval=1`.
Résultat (02/12/2026) : le fichier est lu (`engine ini: ... added as`), et `present_interval = 1` marche au
démarrage (52,6 fps dans les menus, GPU 2-6 ms, replay 1 ms). Mais le jeu appelle `nvnWindowSetPresentInterval(2)`
deux fois, aux mêmes frames 834 et 1185 (chargement du niveau), et repasse à 30 fps : l'`UserEngine.ini` n'a aucune
prise sur cet appel, qui vient du code du jeu (`main+0x1540268`). Correction : `forced_interval` intercepte aussi
`nvnWindowSetPresentInterval` et `nvnWindowBuilderSetPresentInterval` ; le jeu ne voit jamais de changement (il lit
toujours son propre 2).
Mesure du même log (`trace_tl`, en jeu, intervalle remis à 2 par le jeu) : la dernière soumission du jeu arrive à
30,4-32,4 ms du début de l'image, le GPU est occupé 10,6-11,3 ms, la replay 7,6-9,1 ms de CPU. Ces 30 ms peuvent être
le rythme à 30 fps et pas le coût du jeu : à revérifier avec `9cbc368`. Si la dernière soumission reste vers 30 ms et
le jeu sous 60 fps, c'est le travail CPU du jeu qui tient l'image ; mesure suivante alors : un profil Windows
(`ORBITALS_PROFILE`) dans une zone.
Second essai (02/12/2026, `50cb751`) : 51 fps dans les menus (soumission à 7 ms, GPU 3-4 ms), mais **en jeu le
jeu soumet sa dernière commande à 31-32 ms** du début de l'image (30 fps = 33 ms), quelle que soit la cible. Le GPU
(11 ms) et la replay (9 ms de CPU) finissent bien sous 16,7 ms, mais le jeu n'a pas encore soumis. C'est le thread du
jeu, pas notre runtime, qui tient l'image. Prochaine étape : `ORBITALS_PROFILE` sur une zone lente pour trouver où le
jeu passe ses 30 ms.
Premier build de `9cbc368` défectueux (clang-mingw) : déclaration anticipée `static` à l'intérieur du trampoline
externe que `NVN_API` génère → vue comme symbole externe par le linker. `forced_interval` déplacé avant son premier
appelant, sans déclaration anticipée (`f393c60`).
**30 fps stable partout (01/12/2026) :** le GPU finit en 11 ms, la replay en 9 ms, mais le thread du jeu soumet sa
dernière commande à 31-32 ms, ce qui donne exactement 30 fps — ce plafond est dans le jeu, pas dans le runtime.
Tournée de 67 zones (run 46579133302, `7ae7320`, `present_interval = 1`, 01/12/2026) :
- 60 fps ✓ : 2 zones (champ d'astéroïdes - From Push Hulk, cinématique intro Togen)
- 30–58 fps ⚠ : 15 zones (meilleures : GravityHulk_HoverBoardEnd 55, _HoverBoardStart 51, CargoShip_TopDown 46)
- Sous 30 fps ✗ : 50 zones (pires : AsteroidFields - FromColourHulk 3,9 fps, SettlementExterior 7–11 fps)

Les valeurs basses (< 100 images en 10 s) correspondent à des mesures prises pendant le chargement. Tournée complète
(118 zones, run 46598187980) en cours au 01/12/2026 ; résultats à intégrer ici.

**Correction et cause (02/12/2026, orbitals-lab) :** le « 60 fps stable à EnteredDMC » du run 46601579277 était
mesuré sur l'écran du choix des personnages : la séquence du tour n'y avait rendu personne prêt (même rendu, GPU
4-5 ms, que le run 46604384007 resté bloqué là ; corrigé par `a902143`, un déplacement puis A à chaque tour). Dans la
zone (run 46607686685, `present_interval = 1`) : 29,2 fps, dernière soumission à 34 ms, GPU occupé 12 ms. Profil du
thread de rendu du jeu (run 46608730984, 87 066 échantillons, `prof_win.py`) : 75 % dans
`nvnQueueSubmitCommands` → `fence_wait_impl`, c'est-à-dire l'attente d'`ORBITALS_SUBMIT_CATCHUP` (chaque soumission
attend sa replay et son travail GPU, nvn_api_core.c) ; 10 % dans le rythme (`sleep_until`), ~2,5 % dans le sha256 de
`nvn2_program_key` à chaque dispatch. A/B dans la même partie (run 46609668847, `submit_catchup = ab`, `ab = 10`,
`tools/run/ab.py`), dans la zone : sans catchup 18,4-19,6 ms par image (52-54 fps, une image vers 42 ms presque chaque
seconde), avec 31,5 ms (31,7 fps). Le catchup est donc le plafond de 30 fps. Il avait été choisi sur le premier jeu
contre des arbres qui clignotaient sombres une image ; pour Orbitals, à vérifier à l'œil : les 3 captures sans catchup
montrent des gerbes de particules blanches et bleues près des ennemis, absentes de la seule capture avec (effet du jeu
ou défaut, pas encore tranché).

Blocage du GPU sans catchup : dans le même run 46609668847, à la frame 7214 (bloc A, catchup coupé), le GPU n'a pas
fini une passe 1920x1080 en 5 s (`vk: the GPU has not finished submission 94095`), aucun dans les 4 runs avec catchup.
`submit_catchup = report` (run 46651735119, `present_interval = 1`, EnteredDMC) : 25,5 ms par image, 39 fps stables,
aucun blocage en 3 minutes, 10 captures ; l'attente reste ~22 ms par image (« fence/present wait »). Les gerbes de
particules blanches et bleues près des ennemis sont là aussi : effet du jeu ou défaut, à trancher par 10 captures avec
le catchup complet au même endroit.

Les gerbes de particules sont un effet du jeu (propriétaire, 02/12/2026). Blocage du GPU catchup coupé, 4 runs sur 4
(46609668847, 46653613134, 46655224958, 46657624097 ; images 7214, 6582, 6612, 6613 à EnteredDMC, puis abandon
d'Unreal « GameThread timed out waiting for RenderThread » ou perte du device) ; aucun en `report` (run 46651735119,
jusqu'à l'image 8726) ni avec le catchup complet. Les traces par draw (`gpu_crumbs_draw = 1`, anneau porté à 65536
dans `e1901cd` : à 4096 la replay l'avait réécrit) le placent chaque fois dans une suite de draws indirects du
programme `vs 02b97bd4 fs e4950ba9` (`DrawArraysIndirect`, au plus 1 ; son VS ne lie pas de storage buffer 0 :
`ssbo 0 state -1`), suivie d'un draw direct de 18 sommets (`vs 4ba704d0 fs 9a847514`). `ind_read = 02b97bd4` (run
46656635402) : 10 624 draws lus, le GPU a toujours eu 1 instance et la première 0, le jeu 6 soumissions devant la
replay ; la mémoire du jeu tenait parfois des valeurs absurdes à l'enregistrement (`cpu ic 1665483543`, image 2810).
Le nombre de sommets n'est pas dans la ligne `indd:`. `ind_snap = 1` (arguments copiés à la soumission) n'empêche pas
le blocage (run 46657624097) et n'écrit aucune ligne `snap:` : soit la copie n'a pas servi (`vk_mem_gpu_may_write`),
soit les arguments ne sont pas la cause et c'est ce que ces programmes lisent d'autre (les données des particules, ou
une boucle du shader traduit sur des données fausses). À vérifier : le nombre de sommets que le GPU a lu, et les
boucles des deux programmes (`sm86/`, chez le joueur).

**Cause du blocage catchup coupé (run 46668178434, build `6c82cbf`, 02/12/2026) :** à l'image 2863 le GPU a passé
1 s sur la soumission 37081 (sans perte cette fois ; puis 240 s à 52,5 fps sans blocage). Les arguments des draws
`vs 02b97bd4` y étaient des données de particules : normal `vc 23040 ic 1 fi 0` (85 679 draws), là `vc 6334 ic 4655
fi 4654` (29 M sommets) et `vc 0 ic 0xbf800000 (-1.0f) fi 0x3831e7eb`, les mêmes dans la mémoire du jeu et sur le GPU.
`indbad` : le GPU avait écrit sur ces arguments à la soumission 37079 (deux avant le draw). Le recensement d'`IND_SNAP`
le confirme : 100 % des ~134 000 draws indirects par 600 images sont « qu'une écriture GPU peut changer », la copie
n'a jamais servi. Ce sont donc des arguments écrits par un dispatch (Niagara, `DrawIndirectArgsGen` : déjà vu le
26/11 avec des flottants sous les compteurs, nvn2.c), et ce dispatch a écrit des données de particules à leur place.
Lecture : Niagara alloue sur le CPU les zones de ses buffers GPU d'après des compteurs qu'il relit du GPU ; sans le
catchup il les lit avant que le GPU ait fini (jusqu'à 6 soumissions de retard), donc périmés, et deux zones se
chevauchent. Sur la console le GPU a fini quand le CPU lit. C'est exactement ce que le catchup assure, et sur Linux
`ORBITALS_EARLY_READ=3` (pièges en lecture sur les pages que le GPU écrit, le CPU attend la fence au premier accès)
le remplace, d'où le catchup coupé par défaut là-bas. Windows n'a pas de pièges en lecture
(`win32_mem.c` fault_veh : écritures seulement, `mem_trap_init` → 0). **Correctif proposé :** les pièges en lecture
sur Windows (PAGE_NOACCESS sur les pages écrites par le GPU, le gestionnaire vectoriel attend la fence et rend
l'accès), pour activer `EARLY_READ` et couper le catchup comme sur Linux.

Tournée au réglage console, partie 1 (run 46659070501, build `e1901cd`, 02/12/2026), arrêtée à l'arrêt 15
(RoadToDMC) : fps sur 10 s, de 0 à 13 : From Push Hulk 29,4 ; Second Arrival 25,9 ; CompleteColourAndMusic 36,5 ;
DMC 27,6 ; DMCAfterMerchant 48,3 ; DMCDoorFirstTime 30,2 ; EnteredDMC 31,9 ; FirstArrival 24,9 ; From Pump Hulk
31,5 ; FromColourHulk 29,3 ; FromMusicHulk 29,3 ; Merchant Completed 21,0 ; Merchant Entrance 21,3 ;
MerchantPostEntrance 26,2. **Défaut confirmé par le joueur** : « Asteroid Fields - Second Arrival » (n° 2 ; fond noir,
personnages gris, bandes verticales). La liste a aussi « AsteroidFields - Second Arrival » (n° 16) : à comparer. Les valeurs au-dessus de 30 avec l'intervalle 2 sont à comprendre.

**Pièges en lecture sous Windows (`b8be44b`) et piste `SHADOW_CPU_WINS` (02/12/2026) :** avec `early_read = 3`
(run 46682251977) la surveillance s'active mais ne pose aucune page (0 surveillée, 0 attente en mode miroir : à
comprendre), et pourtant 57 fps sans blocage ; ce que `early_read = 3` change d'autre en mode miroir est
`ORBITALS_SHADOW_CPU_WINS` (un octet écrit par le CPU et le GPU va au dernier écrivain dans les write-backs
fusionnés ; sans lui le GPU gagne, et son write-back à la fence écrase les valeurs que le CPU a déjà écrites pour
l'image suivante, vk_mem_merge.c). `submit_catchup = 0;shadow_cpu_wins = 1` (run 46684140409) : 59,8 fps sur 240 s,
1 % bas 58,8, aucun blocage. **Mais ces deux runs étaient à GravityHulk_HoverBoardEnd, pas à EnteredDMC** : le
point de contrôle écrit après la lecture de la sauvegarde au démarrage n'était pas vu (corrigé dans `tour.py`,
`c48ebeb` : la première étape passe deux fois par l'écran titre). Les arrêts 000 et 014 des tournées sont faux pour la
même raison. Run de confirmation à EnteredDMC (46685907051, `submit_catchup = 0;shadow_cpu_wins = 1`) : **blocage** à l'image 5784, même signature (`vs 02b97bd4` indirect puis le draw de 18 sommets), perte du device. `SHADOW_CPU_WINS` n'est donc pas la cause ; HoverBoardEnd n'a simplement pas cet effet. Piste suivante : pourquoi `early_read = 3` ne surveille aucune page en mode miroir (`mem_early_watch` saute les pages sans `gpu_wrote`, nourri par `vk_mem_gpu_pending` : à vérifier qu'il l'est hors shadow).

**Pièges en lecture sous Windows : résultat (02/12/2026, soir).** `early_read = 3` ne surveille rien ici (la règle
« seulement si le précédent écrivain n'a pas fini » ; la replay n'a que ~6 soumissions de retard pour ~12 par image).
`early_read = 2` (surveille ce que la soumission courante écrit ; run 46688523575) : pas de blocage en 4 min mais
33 fps, le jeu lisant à chaque image un rapport d'occlusion juste après sa soumission (~15 ms d'attente, code de
`orbitalgame.dll`). `ORBITALS_EARLY_READ_COUNTERS` (`6eb5277`) laisse ces compteurs hors surveillance ; A/B
(run 46694002243) : A (compteurs libres) 17,8 ms, B 23,3 ms, puis **blocage dans un bloc B** à l'image 6348, même
signature. Les pièges en lecture n'empêchent donc pas le blocage : la cause n'est pas une lecture trop tôt du CPU
(ou pas seulement). Coût mémoire : avec les pièges, 18 Gio privés contre ~10 (les tables par page de
memory_early.c sont validées en entier par `plat_mem_alloc` sous Windows) ; à réserver paresseusement avant d'en
faire un défaut. Récapitulatif catchup coupé à EnteredDMC : 6 blocages sur 7 runs (le 7e avec `ind_read`).
`submit_catchup = report` : aucun blocage en 1 run de 3 min (39 fps), à répéter.
Piste suivante : le sens GPU, pas le CPU. En mode miroir la synchronisation CPU -> miroir copie les pages que le CPU a
écrites ; si elle recopie dans le miroir une page qui tient aussi des arguments que le GPU vient de calculer, avant que
le write-back les ait remis en mémoire du jeu, le draw lit les anciens octets (avec le catchup le write-back est
toujours passé). À vérifier avec `ORBITALS_SHADOW_LOST` / `ORBITALS_MIRROR_REUP` et les lignes `indbad` (le GPU avait
écrit ces arguments deux soumissions avant).

**Cause du blocage trouvée et corrigée (`e8c5d9b`, 02/12/2026, soir).** En mode miroir, le write-back fusionné d'une
écriture de shader (storage buffer ou texel buffer, dont ceux de Niagara) est une copie du thread de complétion dans la
mémoire du jeu après la fence, alors que la synchronisation CPU -> miroir de la soumission suivante est une copie GPU
depuis la mémoire du jeu. Sans le catchup le GPU faisait cette copie d'abord : une page que le CPU avait aussi écrite
remontait avec les anciens octets par-dessus les arguments qu'un dispatch venait de calculer. `ORBITALS_WB_ORDER`,
qui ordonne déjà le shadow, couvre maintenant le miroir : le write-back fusionné marque ses pages (table par blocs de
65 536 pages, la table plate du shadow aurait validé 1 Gio sous Windows) et une synchronisation qui en remonte une fait
attendre la partie (`wb_wait`, sur le thread de replay). Run 46698869149 (`submit_catchup = 0`, EnteredDMC) :
**aucun blocage en 4 min** (jusqu'à l'image 19 379), **44,4 fps** (1 % bas 39,6), ~315 parties attendent par ligne de
log, mémoire privée 10 Gio. Confirmation (run 46700508294) : **aucun blocage non plus** (2 sur 2, contre 6 sur 7 avant), mais 32,8 fps : le GPU y ralentit au fil du run (occupé 9,7 puis 11,6 ms par image, 8,8 dans le premier) et chaque attente du write-back dure ~14 ms (6,7 dans le premier). Captures normales. Remontées différées au lieu d'attendre (`e3648db`, run 46704025198) : aucun blocage (3 sur 3), captures normales, ~280 pages différées par ligne de log, mais 34,4 fps : la limite est ailleurs. Le thread de replay passe 509 ms par seconde à enregistrer dont 325 sur le CPU (sans protection : 490 dont 456), il est donc bloqué ~180 ms/s dans l'enregistrement même ; profil du thread de replay (run 46705793695, `profile_replay = 1`, 35,6 fps) : **65 % inactif** (attente de travail dans `replay_main`), 3,5 % dans les requêtes de write-watch de `vk_mem_mirror_begin`, ~5 % dans `texel_view_make` ; ce n'est donc pas lui qui tient l'image. Côté jeu : thread de rendu bloqué sur des fences 73 % du temps, chaque acquisition d'image du swapchain attend le GPU ~21 ms (`1800 waited for the GPU`). Profil du thread de rendu du jeu dans les mêmes conditions (run 46707084462) : 55,6 % dans `acquire_wait` (l'image du swapchain attend que le GPU ait fini), 23,9 % dans `sleep_until` (le rythme à 60 Hz), 2,3 % dans le sha256 de `nvn2_program_key`. Le jeu attend donc la fin du GPU, qui attend la replay. Lignes `vk: timeline` (moyenne sur 600 images) : sans protection (52 fps, blocages) la replay finit à 14,3 ms (CPU 9,2) et le GPU à 17,3 ; avec l'attente (`e8c5d9b`) 18,7 et 22,1 ; avec le report (`e3648db`) 20,9 et 21,4, CPU de la replay 9,8. La replay fait le même travail mais finit 5-6 ms plus tard : ce sont les ~180 ms/s hors CPU dans l'enregistrement. **Question ouverte** : où la replay bloque-t-elle hors CPU pendant l'enregistrement (verrous `gen_lock`/`use_lock` contre le thread de complétion, dont `wm_done` prend `gen_lock` pour ses requêtes de write-watch ; requêtes `GetWriteWatch` ; défauts de page) ? Un profil avec `ORBITALS_PROFILE_CHAINS=1` sur une courte fenêtre (`ORBITALS_PROFILE_FRAMES`) montrerait les chaînes bloquées, ou `ORBITALS_LOCK_PROF`. Dans le profil du thread de replay, `GetWriteWatch` (`plat_mem_written`) fait 8,4 % et `texel_view_make` ~6 % ; cela n'explique pas 5-6 ms. A/B `wb_order = ab` (run 46708815596) : B - A = -0,34 ms, 55,9 fps, médiane 16,67 ms, GPU 4,9 ms : la protection ne coûte rien ; **mais ce run a joué l'introduction et la colonie** (le second passage par l'écran titre a lancé une nouvelle partie, enregistrée dans la sauvegarde du joueur : depuis orbitals-lab `10b506a` les runs utilisent une copie du profil). Les 33-44 fps des runs précédents à EnteredDMC viennent donc d'autre chose que la protection (variation du GPU d'un run à l'autre, déjà vue le 02/12) : à remesurer par A/B à EnteredDMC. A/B à EnteredDMC sur la copie du profil (run 46714574915, `zone_gpu.txt`) : **blocage dans un bloc B** (ordre actif), même signature. Trou du report : une page différée remontait dès que son write-back avait tourné, même si une soumission plus récente l'avait réécrite dans le miroir entre-temps ; corrigé (`f9b6543` : elle attend le write-back le plus récent sur elle). **Fréquences du GPU** (`tour\gpu.csv`) : la moitié du run en P3 à 500-800 MHz au lieu de 2 500, charge 38 % ; l'image étant tenue par des attentes, le GPU chôme, le pilote NVIDIA baisse sa fréquence et son travail dure 3-4 fois plus : c'est la variation de 4,9 à 10 ms de GPU d'un run à l'autre. À essayer : « Gestion de l'alimentation : performances maximales » pour orbitals-together.exe dans le panneau NVIDIA. Avec `f9b6543` (run 46716565928, ordre actif tout le run) : aucun blocage en 4 min (jusqu'à l'image 18 859), 42,2 fps, 1 % bas 36,7 ; ~2 150 pages différées par ligne de log ; GPU sous 1 500 MHz 74 s sur 174, charge 36 %. Avec « performances maximales » réglé par le joueur (run 46719291060) : GPU à 2 598 MHz en moyenne (1 s sous 1 500), aucun blocage (2 sur 2 avec `f9b6543`), mais 43,4 fps : la replay finit à 14 ms, le GPU à 15 ms, et chaque acquisition d'image attend 18,5 ms. Cause : `acquire_wait` (nvn_api_obj.c) attend la fin GPU de l'image qui a remplacé l'image acquise, c'est-à-dire la trame tout juste envoyée ; le CPU et le GPU ne travaillent donc jamais en même temps. `ORBITALS_ACQUIRE_OWN` (`7d87bc4`, A/B) attend à la place la trame qui a dessiné l'image en dernier, ce que demandait l'arbre sombre du 06/11. A/B `acquire_own = ab` (run 46722253563) : non concluant, 20 fps des deux côtés (B - A = +0,34 ms), la replay occupée 100 % pour 10 ms de CPU par image. Profil de la replay dans cet état (run 46724035446, 29,7 fps) : **~20 % dans `GetWriteWatch`** (10,5 % depuis la pré-photo de `vk_mem_mirror_begin`, 6,5 % depuis `mirror_sync`, le reste textures et write-backs), environ 6 ms par image. Lignes `mem: write-watch` : le même travail (≈ 600 requêtes sur ≈ 900 Mio, ≈ 850 pages écrites par image) a coûté 1,2-1,9 ms par image dans les premiers runs du 02/12 et 9-10 ms dans les deux derniers : l'appel système lui-même est devenu 5 fois plus lent sur la machine (hypothèse : le coût des invalidations de TLB de la remise à zéro, qui croît avec les threads actifs du processus ; non prouvé). **Piste** : sortir la pré-photo du thread de replay (AGENTS : rien de sériel qui puisse tourner ailleurs), par exemple au moment de la soumission du jeu ou sur un thread à part, et regrouper les requêtes (une par image plutôt qu'une par soumission). **Contrôle (run 46726038706, build `f9b6543`, mêmes réglages que 46719291060, GPU à 2,6 GHz) : 52,9 fps sur 240 s à EnteredDMC sans blocage, `GetWriteWatch` revenu à 2,0 ms par image.** Les deux runs lents étaient sur `7d87bc4` (dont le seul changement, `ACQUIRE_OWN`, est éteint par défaut) : coïncidence ou effet à trouver ; A/B `acquire_own` relancé. **A/B `acquire_own` refait (run 46727610153, `7d87bc4`) : 57,6 fps sur 240 s, aucun blocage, A 17,63 ms (médiane 17,29), B 17,23 ms (médiane 17,23), B - A = -0,40 ms ; `GetWriteWatch` 1,8 ms ; captures normales.** Les 20 et 29,7 fps des deux runs précédents venaient donc de l'état de la machine à ce moment-là (`GetWriteWatch` 5 fois plus lent), pas du code. Réglage du 60 fps à ce jour : `present_interval = 1`, `submit_catchup = 0` (avec `f9b6543` : ordre des write-backs du miroir), et « performances maximales » dans le panneau NVIDIA. Pour 60 fps : réduire ces attentes (n'attendre que si
la page remontée chevauche les octets du write-back à venir, ou fusionner la remontée par octets).

Tournée au réglage console, partie 1b (run 46669780347, arrêts 14-39) : fps sur 10 s — RoadToDMC 31,0 (zone fausse,
voir ci-dessus) ; Second Arrival 20,5 ; MusicHulk 37,2 ; CargoShip Entrance 48,8, EvilEye 40,8, Freeze 28,5, Obstacle
31,0, Pool 31,9, TopDown 43,5 ; ShipGraveyard FromJaga 24,8, FromSettlement 28,0, SecondArrival 34,7 ; ColourHulk
BlueArea 15,0, GreenArea 25,8, RedArea 19,9, Entrance 24,1 ; FacTower_PistonDoor 37,0 ; FactoryTrench Entrance 14,3,
FanPuzzle 24,4, MineCart 15,1, PostElevator 17,0, ReactorTube 19,5 ; GravityHulk_2D 15,1, 2D_End 19,9, Entrance 27,6,
HoverBoardEnd 56,4. Captures suspectes, à voir avec le joueur : CargoShip_EvilEye (écran noir sous la barre du boss),
CargoShip_TopDown (presque noir), GravityHulk_2D (tout noir), GravityHulk_2D_End (même image que « Asteroid Fields -
Second Arrival » : fond noir, personnages gris, bandes verticales), ShipGraveyard_SecondArrival (bandes verticales
colorées sur la scène). « AsteroidFields - Second Arrival » (n° 16) est normale.

**Tournée à 60 fps dans l'ordre de l'histoire, partie 1 (run 46733455709, `7d87bc4`, `present_interval = 1;
submit_catchup = 0`, arrêtée au 18e arrêt sur demande du joueur).** Défauts vus par le joueur, confirmés sur les
captures quand c'est indiqué :
- AfterFiresPutOut (2e arrêt) : personnages qui « glitchent » ; capture : une silhouette translucide d'un personnage
  dans la moitié gauche (image fantôme : vecteurs de mouvement ou historique temporel faux ?).
- FirstArrival : un rayon horizontal qui ne devrait pas être là ; capture : une bande translucide horizontale sur les
  deux moitiés, et des bandes verticales colorées au bord droit.
- RoadToDMC : artefacts quand la caméra bouge ; capture : moitié gauche presque noire.
- Merchant Completed : un rayon multicolore en diagonale ; capture : le rayon, et des bandes verticales colorées au bord
  gauche.
- DMCAfterMerchant : aucun décor (le cœur de l'astéroïde manque) ; DMC, le même endroit, l'a. Déjà ainsi à 30 fps
  avec le catchup (tournée du 02/12) : pas lié au 60 fps.
Les bandes verticales colorées reviennent dans FirstArrival, Merchant Completed, PostCutscene02, « Asteroid Fields -
Second Arrival », GravityHulk_2D_End et ShipGraveyard_SecondArrival, à 30 comme à 60 fps : sans doute un seul effet
mal rendu. Prochaine mesure : une capture d'image (ORBITALS_CAPTURE, tools/test/replay.sh) à FirstArrival pour
trouver le draw qui les fait.
fps sur 10 s à 60 Hz (sous-estimés juste après le chargement : EnteredDMC 22,7 ici contre 57,6 sur 4 min) : Intro
38,6 ; AfterFiresPutOut 60 ; Exterior_Intro 60 ; PostCutscene02 57,3 ; FirstArrival 39,8 ; From Push Hulk 52,1 ;
RoadToDMC 47,9 ; DMCDoorFirstTime 48,5 ; Merchant Entrance 17,2 ; MerchantPostEntrance 57,9 ; Merchant Completed
31,3 ; DMCAfterMerchant 59,6 ; DMC 34,9 ; EnteredDMC 22,7 ; ColourHulk Entrance 35,5, BlueArea 19,7, GreenArea 25,7,
RedArea 24,1.

**Bandes verticales et fantôme : analyse des dumps (02/12/2026, soir ; orbitals-lab dump_defects, dump_late,
dump_draws_08).** Les deux défauts naissent au même endroit : la passe qui compose la translucidité séparée dans
l'image de chaque joueur (`fs dc8d901c8e29b86e`, une par joueur, vp 0,0 ou 960,0) ; l'entrée en cause est le buffer de
translucidité (rgba16f 1920x1080), qui contient déjà les bandes. Elles y sont dessinées par les sprites Niagara
`vs 1ab56639e73cd928 fs e7d276f226a6542c` (draw indirect, 111 instances) : leur buffer de données de particules
(texel buffer fmt 0xa, 7168 floats = 56 colonnes de 128 particules, à 0xfb4155000 / 0xfb415c000 en double buffer) a
les colonnes 0-49 plausibles et **les colonnes 50-55 pleines de bits aléatoires** (NaN, 1e28...), identiques côté GPU
et en mémoire du jeu. Il est écrit par la simulation `cs 8565c0bec0a2b25c` (pass 63/65, lit le buffer de l'image
précédente). Dump des buffers de cette simulation : run 46751799685. Résultat : la simulation (SPIR-V décompilé, spirv-cross) n'écrit que les colonnes 0-49 (stride en c4 m0[11].z = 128) ; 50-55 ne sont jamais écrites, donc leur contenu est celui de la mémoire. Mais la table d'attributs du sprite (ubo c6 m0[9]-m0[15] : 26, 48, 1, 5, 9, 45, 42, 37, 34, 24, 29, 23, 22, 0...) ne lit rien au-delà de 49 : cette piste est fermée, les colonnes lues sont plausibles. Le draw 57 n'était qu'un candidat (le changement de la bande de pixels dans une image où les bandes étaient faibles). Suite : refaire le dump par draw sur une image où les bandes sont fortes et sur une bande verticale qui les traverse, pour désigner le draw sans ambiguïté.

**Draw des traînées trouvé (01/12/2026, run 46753830999, dump par draw sur la bande x 150-270) :** le draw 59, sprites
Niagara `vs c7b43b7f3893e0b5 fs f620a9ab984a4550` (indirect, 18 instances), le même couple que les traînées de
novembre (voir « dump_streak1 » plus bas). Son buffer de particules (texel buffer fmt 0xa, 3072 floats = 48 colonnes
de stride 64, en double buffer à `0xfc1aa3f00` / `0xfd1c7cf00`) a des octets d'autres données (7,9e34, -4,4e-19...)
dans les colonnes 8, 10, 15, 16, 29, 30, 38 et 39, pour les 18 particules, identiques côté GPU et en mémoire du jeu ;
le sprite lit 29 et 38 (taille probable), d'où les quads immenses. Ce buffer n'est écrit que par le dispatch de
spawn `cs 7be4efdf1fd1cd3a` (un groupe), qui lit celui de l'image précédente. Décompilé : une nouvelle particule
reçoit 0 dans ces colonnes ; une particule existante (`index < compte`, compte lu dans le buffer de compteurs r32ui
partagé, emplacement ubo c1 m0[11].w) les recopie telles quelles (29 et 30 reçoivent 38 et 39). Les déchets ne sont
donc jamais produits par ce shader : ils ont été là une fois (à la naissance de l'émetteur ?) et se recopient d'une
image à l'autre ; les colonnes calculées se réparent, les colonnes recopiées non.
**`memory = import` (run 46756471586) :** les traînées restent (plus fortes, dans la vue gauche), à 11,7 fps. Le
miroir VRAM n'est donc pas en cause cette fois, au contraire de novembre. Hypothèse : à la première image de
l'émetteur, le compte lu n'est pas 0 (emplacement de compteur pas remis à zéro ou lu ailleurs), et les particules
« existantes » sont recopiées d'un buffer jamais écrit. Mesure : `ORBITALS_SHADOW_WATCH_CS_HUGE=1` (`e7dc99a`), avec
`shadow_watch_cs = 7be4efdf1fd1cd3a` : la première fois qu'un de ses dispatches écrit des flottants >= 1e30, inf ou
NaN dans un buffer, les copies avant/après de chaque dispatch de cette image et des deux d'avant (compteurs, source,
destination) vont dans `logs/cswatch_*.bin` (scénario orbitals-lab `huge_spawn_08.txt`).
**Résultat (run 46764461844, `d9b4321`) :** à l'image 6453 le spawn écrit un nouvel émetteur correctement (zéros
dans les colonnes 8, 16...) ; avant le dispatch de l'image suivante qui relit ce buffer, **10 012 des 10 040 octets
qu'il avait laissés à 0 contiennent d'autres données** (octets d'aspect image), aucun des autres n'a changé ; même
profil pour un second émetteur. Le compteur de l'emplacement lu valait bien 0 avant (nouvel émetteur). Premier essai
de correction, `ORBITALS_WB_STALE` (`0749fac`, recopier les octets du miroir sous les écritures du GPU quand la
mémoire du jeu s'en écarte sans que le CPU l'ait écrite) : 0 octet remplacé, toutes les pages concernées avaient été
écrites par le CPU depuis la base (runs 46768192669, 46768991764) ; retiré (`3ad69f5`). Ces octets sont donc écrits
par le CPU du jeu dans une mémoire que le GPU utilise encore comme buffer de particules : le jeu réutilise cette
mémoire plus tôt que sur la console (le GPU en retard sur le CPU), la même famille que le gel sans catchup.
Mesure en cours : la même rafale de captures avec `submit_catchup = 1` (30 fps, comme la console).

**Prochaine étape :** profil Windows du GameThread dans `SettlementExterior_PostDMC` (11 fps) avec
`ORBITALS_PROFILE=profile.bin ORBITALS_PROFILE_RENDER=1 present_interval = 1` via le scénario
`profile_60fps.txt` du runner (`--only SettlementExterior_PostDMC`). La question : est-ce un sleep délibéré à 30 fps
dans Unreal (patchable via `ORBITALS_ENGINE_INI`) ou du vrai travail de rendu ? `tools/analisis/prof_win.py` lit le
fichier `.bin`.

## 5. The player's side

- Shaders are translated in the background during a run (`runtime/gfx/nvn/host/gfx_shader_auto.c`, 21/11/2026);
  not yet checked on the player's machine.
- A Linux package that starts on non-rolling distributions, and the launcher tested on more Windows machines.
- Steam Remote Play Together checked with Orbitals ([remote-play.md](remote-play.md)).

## 6. Update du 24/11/2026 — état réel après les derniers logs

Cette section fait foi sur les conclusions les plus récentes et corrige les hypothèses historiques des sections 1.2 et 1.1b. Les détails des dumps et des instructions sont conservés dans [orbitals-startup-crash-analysis.md](orbitals-startup-crash-analysis.md).

### 6.1 Crash B : le read à 0x104 n'est pas un crash TLS

- Le nom nn::os::GetTlsValue était un symbole voisin trompeur. Le défaut se produit dans le code du jeu, dans f_7001759b20 = main+0x1759b20.
- Le dump du 22/11 montre un enregistrement de 0xE8 octets valide, présent dans la liste, mais dont le pointeur de sous-table à +0x00 est nul et l'état à +0x50 vaut -1. Le code calcule ensuite une adresse à partir de cette base nulle et lit 0x104.
- Le correctif rec-null-guard / v2 protège cette lecture et permet à l'exécution de dépasser ce point. Cela constitue un contournement ciblé du crash, pas encore une preuve que les valeurs d'une sous-table absente sont sémantiquement correctes.
- La PR #19 (fix/record-subtable-175dc04) ajoute un second garde indépendant à main+0x175dbec, validé contre le mot d'instruction original f9400008. Le fallback redirige la base nulle vers la page zéro ; il doit encore être validé dans le jeu.
- Ne pas modifier TPIDR, l'allocation TLS ou le scheduler sur la seule base de ce crash : les éléments recueillis ne démontrent pas une panne de TLS.

### 6.2a Crash memcpy : l'index -3 sélectionne le record fautif (25/11/2026)

- Le helper `+0x40CE0` reçoit le même `Cpu *` que le caller et lit `Cpu.x0/x1/x2`. `rt_dispatch(Cpu *c)` et `hostfn_entry(Cpu *c)` transmettent le pointeur `c` sans copie.
- Le chemin crash est le large-copy branch : `X25=0x01490140`; `X2=X25*4=0x05240500` (86 246 656 octets); `ja 0x1B5A937E` contourne le petit-copy branch.
- Source `X1=0x01460149013D0140` chargée depuis `[rcx+r8-0x10]`; count depuis `[rcx+r8-0x08]`. Le premier champ est sauvegardé en local puis remis à zéro; le second fournit le low dword utilisé pour X25.
- **Lien direct avec l'objet -3 :** `Cpu.x27=0x0CE01F2C00`, `[x27+0xD0]=0`, `[x27+0xD8]=-3`. Le caller prend la base `x27+0x10`, applique `-3*0x40=-0xC0), puis sélectionne le record base `0x0CE01F2B10`.
- Dans ce record, source `+0x30 = 0x0CE01F2B40`; count `+0x38 = 0x0CE01F2B48`. Le source field contenait `0x01460149013D0140` avant d'être effacé; le count low dword est `0x01490140`.
- **Correction :** l'index -3 est directement impliqué, mais via une stride de `0x40`, pas le calcul indépendant `(2-EDX)*0x38` à `+0x1B5A8FF0`.
- **Prochaine étape :** identifier le propriétaire et le producteur du record `0x0CE01F2B10), et comprendre pourquoi le slot sélectionné par -3 contient une valeur non-pointer dans son champ source et un count de `0x01490140`. Vérifier si l'index -3 est attendu, stale ou hors limites. Ne pas patcher memcpy/memmove.
- L'extracteur GitHub dump maintenant le record dérivé, le count qword, les occurrences des valeurs fautives et les régions mémoire. La relance Actions est encore en file d'attente; aucun nouvel artefact de cette extraction n'est disponible à cet instant.
- Détails : [index -3 et record source/count exact](orbitals-startup-crash-analysis.md#25112026-the-index--3-directly-selects-the-bad-sourcecount-record).

### 6.2 Crash A : le Binned3 tente de libérer sa propre pile

- Le log du 24/11 (build 0.2.0-g1617c23, fichier daté 20261124-002310) ne montre plus le read AV à 0x104. Il se termine plus tard, au chargement / choix du personnage (~15 s), par FMallocBinned3 Attempt to free an unrecognized pointer %p.
- Chemin relevé : main+0x175a16c -> main+0xb9214 -> main+0x181cc8 -> main+0x1f9878, puis AbortImpl. Le dump hexadécimal de pile ajouté par la PR #18 permet de retrouver l'argument variadique %p.
- Dans le log du 24/11, le pointeur transmis à Free est 0x1183f9f1c et le SP du thread qui avorte vaut 0x1183f9e00 : le pointeur vaut exactement SP + 0x11c. Le log du 23/11 présente la même forme (x1=0x115eaef1c). C'est donc une adresse dans la pile du thread, pas une allocation heap valide.
- Conclusion actuelle : le parcours de records récupère dans le champ +0x30 d'un élément imbriqué une adresse de pile, puis la transmet à Free. Le code de nettoyage copie cette valeur ; le producteur qui l'a initialement écrite reste à localiser. Les adresses 0x84014a400, 0x84014a410 et 0x84014a4dc repérées comme voisines dans le dump ne sont pas le pointeur fautif confirmé ; ne pas les utiliser comme cible de patch.
- Outil ajouté : recomp/peek_words.py, lecture seule du .text NSO, pour extraire les mots d'instruction au format patches-v1. Il faut l'exécuter sur l'ExeFS local aux trois fenêtres main+0x1f9878, main+0xb9214 et main+0x181cc8. Le patch ne doit être écrit qu'après identification de l'instruction qui propage la valeur de pile vers Free.
- Aucun correctif Crash A n'est encore établi. Ne pas confondre ce problème avec le Crash B et ne pas présenter le garde 0x104 comme une correction du Binned3.

### 6.3 Portée des builds et des PR

- La PR #18 ajoute le dump brut de 0x2000 octets de pile au chemin svc_fatal ; c'est un changement diagnostique.
- La PR #19 est un garde runtime/générateur optionnel pour la seconde lecture de sous-table ; elle ne contient pas une DLL de jeu déjà recompilée. Le workflow Windows runtime-only ne régénère pas le code du jeu. L'activation effective du patch généré exige encore le cycle de génération/compilation de la DLL de jeu.
- La PR #16 (barrière mémoire partagée Niagara) et la PR #17 (suivi de propriété GPU des storage images) sont présentes dans l'historique fusionné. Leur présence dans le dépôt ne prouve pas à elle seule que chaque correctif a été testé visuellement dans Orbitals.
- Ne pas lancer une régénération/recompilation complète pour une simple analyse de logs ou l'extraction des mots du NSO.

### 6.4 Graphismes : ce que les traces établissent

- La trace 3D montre que la grille de lumières 3D (20x20x100) est effacée à 0xffffffff, puis réuploadée depuis une mémoire invitée qui contient des zéros ; aucune écriture de remplissage de grille n'a été observée. La cause peut être en amont (culling CPU / données de lumières) ou dans le rôle réel de cette grille : ce n'est pas encore tranché.
- Le volume R8 1024x1024x8 est écrit par le compute 9d8184019bd59e6d à la frame 417 puis échantillonné à la frame 1505 ; aucune réupload ultérieure depuis la mémoire invitée n'a été observée dans la trace fournie.
- Le fragment shader d'éclairage d18042401d56bbea dépend notamment de la profondeur, du G-buffer, de la couleur de scène, de la grille, du volume R8 et du SSBO binding 4. La trace fournie ne contient pas encore tous les éléments permettant de conclure sur ses entrées.
- La dernière session de log atteint le menu et se ferme normalement ; elle ne prouve pas que textures, ombres, lumières et reflets sont visuellement corrects. Il faut une capture ciblée du shader d'éclairage et comparer ses entrées/sorties avec Lichii.
- Le correctif de Niagara concerne les dépendances implicites de mémoire partagée du shader radix-sort d032ce5090303e01. Il ne faut pas le présenter comme une correction générale de tous les shaders.

### 6.5 Prochaines actions vérifiables

1. Extraire les mots d'instruction du NSO local autour des trois offsets du chemin Binned3 avec recomp/peek_words.py.
2. Suivre la valeur SP+0x11c en remontant le code généré jusqu'à l'écriture fautive ou au champ de record mal initialisé ; proposer ensuite un patch local validé par mot original.
3. Garder Crash A et Crash B comme deux défauts distincts dans les rapports, les branches et les tests.
4. Pour les graphismes, capturer le fragment d18042401d56bbea et ses ressources au même passage/frame que les traces 3D ; comparer avec Lichii avant de modifier le shader ou le suivi mémoire.


**Correction du log exact fourni (20261124-002310) :** SP fatal = `0x1183f9e00`, x1 = `0x1183f9f1c`, soit exactement `SP+0x11c`. La paire `0x11e2b4...` ne correspond pas à ce fichier de log. L'analyse NSO précise désormais la chaîne : `main+0x1759e38` lit X9 depuis `[X8-0x10]`, `main+0x1759e4c` le copie dans `[SP+0x80]`, `main+0x1759e50` efface le champ source, puis `main+0x175a160/168` recharge cette valeur et appelle `FMemory::Free`. Le code qui écrit initialement `[X8-0x10]` reste à identifier.


**Précision structurelle du 24/11 :** le chemin Crash A repasse par le même tableau de records de `0xE8) octets que Crash B (`[X21+0x158] + index*0xE8`). Chaque record contient un tableau imbriqué de 64 octets (pointeur à +208, compteur à +216, stockage inline possible à +16). Le nettoyage lit le champ +0x30 de l'élément (`[X8-0x10]`), le déplace dans `[SP+0x80]`, efface le champ d'origine puis le libère. Cela lie les deux crashes à la même famille de records, sans prouver que leurs champs fautifs ont le même producteur.

### 6.6 Shaders traduits au setup (25/11/2026)

- Les programmes d'Orbitals sont lus dans les bibliothèques de shaders Unreal (`Orbitals-Switch2.utoc/.ucas`) par
  `tools/shaders/iostore.py`; les groupes, compressés en Oodle par Unreal, sont décodés par `orbitals-together
  --oodle-batch` (ooz, GPL-3.0-or-later, `runtime/third_party/ooz`). 23 432 programmes, dont les 820 clés relevées dans
  `pipeline-keys.bin` d'une partie. L'étape `shaders` du setup les traduit tous avant le premier lancement.
- À vérifier sur la machine du joueur: durée de la traduction, nombre d'échecs (`spirv/failed.tsv`), et l'effet sur
  l'image (plus de passage noir aux endroits nouveaux).
- Crashs: `rec-null-guard` corrigé (`asr` au lieu de `lsr`, et un `lsl #8` en trop) et second garde
  `rec-null-guard-vector` à `main+0x175dbec`; le log du build `b1bcbf4` atteint ce second site, ce qui confirme le
  premier correctif.
- Traducteur, sur les 23 432 programmes hors jeu (25/11/2026): 97,5 % traduits au départ; les handles OR'és par un
  ULOP3 sous garde uniforme (`VOTEU.ANY`, `PLOP3 P = UP`) étaient la première cause. Après le correctif: 98,8 %
  (280 échecs, 0 nouveau), et les 3 programmes vus en jeu qui échouaient passent, dont `93b54007c4699bde` et
  `e2d9a1f0ae647869` (1.3, refusés depuis le 17/11). Restent surtout `tex_scr_b_noConst_` (82), `tex_scr_urc_` (68),
  `STS.S16` (62).

### 6.7 Cause des crashs aléatoires trouvée (25/11/2026)

- Le parcours de records du jeu (`f_7001759b20` et voisines) lit une liste `{index, cible}` que le GPU écrit puis
  recopie dans un tampon de relecture (`main+0x1583dc0`). Le CPU la lisait toujours fausse (compte > 0xfff), et une
  paire au hasard faisait dépiler un record sous l'index 0: les crashs memcpy, Free d'adresse de pile et 0x104.
- Producteur: compute `567ed7cdc5b1df36` (compte atomique au mot 0, paires ensuite), bien traduit. Le compte n'était
  jamais remis à 0: `565a0b530c43107c` le fait par un `STG` sur une adresse chargée de c[3][0x10], que la recherche à
  l'exécution ne connaissait pas (store perdu). Corrigé dans le traducteur (docs/shaders.md, 25/11/2026). Les deux
  gardes de records restent comme protection. Les sondes (`ORBITALS_TRACE_READBACK`, `ORBITALS_TRACE_CS`) restent
  jusqu'à la confirmation en jeu.
- **Confirmé en jeu (25/11/2026, build `3d49420`):** 4 parties jusqu'au niveau, fermées normalement, aucun crash. Les 96
  lectures du tampon de relecture donnent un compte de 2 et les paires `{0,3} {1,3}` (avant: compte aléatoire à chaque
  lecture). Aucun programme sans SPIR-V dans ces parties.

### 6.8 État au 27/11/2026 (branche `orbitals-port`, build courant `ec65fcb`)

Cette section fait foi pour la reprise. Les détails techniques de l'astéroïde sont en 1.1b (fin du paragraphe sur le
streaming des mips).

**Confirmé en jeu**

- Scintillement corrigé (`6906362`, logs76) : les tampons transitoires n'avaient pas les bits d'usage texel buffer.
  `0a474bf` est conservé : une buffer texture ne se résout jamais en image.
- Flammes et nuage de fumée noire corrects depuis logs76 (dit par le joueur).

**Astéroïde à rayures : correction `e30dd58`, à confirmer**

- Le défaut : des taches ou rayures (vert, violet, jaune, orange et noir) sur la partie droite du gros astéroïde, vu
  par le hublot, côté gauche de l'écran partagé, vers 50 s après la sortie du sas. Le motif change d'une partie à
  l'autre.
- logs80 a donné la condition : propre au premier passage, cassé après un retour au menu principal suivi de
  « Continuer ». Le dump (avec `DUMP_TEX=1920x1080`) montre les rayures dans la couleur de base du G-buffer : une
  texture de la passe de base contient les texels d'une autre texture.
- La cause : une texture finalisée puis recréée à la même adresse avec le même descripteur reprend l'entrée libérée
  (`entry_of`, vk_tex_alias.c), avec le `gpu_lv` de l'ancienne texture. Les mips écrits par le CPU tombaient alors sous
  la règle « niveau entier » de `merge_cpu_writes`, que la course du streaming fait échouer (le cas de `6c1523e`).
  `e30dd58` efface les niveaux nommés par des copies à la reprise (`revived`). Les rendus, clears, images de stockage
  et alias (`gpu_lv` = ~0u) ne sont pas touchés.
- logs81 (build `e30dd58`) : la correction se déclenche (lignes `taken back at its address; the levels its last
  life's copies wrote (...) are the storage's again`, dont une texture 512x512 à 10 niveaux). Le joueur n'a pas encore
  dit si les rayures ont disparu.
- **Confirmé en jeu (logs83, build `81c27bf`, 27/11/2026) :** le joueur ne voit « aucun problème ». La correction se
  déclenche 8 fois (des mip chains de 128x128 à 1024x1024, niveaux `0x1fc` à `0x7fe`). `6c1523e` est gardé : la course
  qu'il traite existe dans le code, et `e30dd58` s'appuie sur sa règle des niveaux du stockage.

**Gel « GameThread timed out waiting for RenderThread » (2 parties sur 5 ; logs75, logs78, logs81)**

- Abandon du jeu après 120 s (`svc 0x26 Break`). La pile du RenderThread est identique à chaque fois, adresse pour
  adresse : `sdk+0x1670c8` (`SdkConditionVariableType::TimedWait`), `sdk+0x173a28`, `main+0x89ac8`, `main+0x3bfec`,
  `main+0x24c68c`, `main+0x1d96aac`, `main+0x1d9b64c`, `main+0x1719050`, `main+0x1d77d64`, `main+0x1d761e0`,
  `main+0x1641f84`, `main+0x32a0c`.
- Le diagnostic `c03f2a0` (logs81) établit que la variable de condition (clé `0x5a009f1e4`) a reçu son dernier signal
  120,061 s plus tôt, de Foreground Worker #1, **avant** le début de l'attente (40 770 signaux au total), et aucun
  depuis. Notre noyau n'a donc perdu aucun réveil : personne n'a signalé.
- `wait_woken` (kernel.c) termine une attente à durée finie à son échéance. Une attente de 120 s dans `TimedWait`
  signifie donc un délai demandé par le jeu supérieur à 120 s, en pratique infini.
- RHIThread, RHIInterruptThread et les workers attendent du travail. Dans logs81, Foreground Worker #0 était sur un
  cœur (travail audio Wwise, réveillé par `AK::AudioMgr`), mais il était au repos dans logs75 et logs78 : sans
  rapport.
- Hypothèse, non vérifiée : le RenderThread attend sa prochaine commande sur l'événement de sa file de tâches Unreal,
  pendant que le GameThread attend une barrière de rendu ; le réveil de la file aurait été manqué.
- Vérifié sans défaut : la traduction des barrières (`DMB` en fence seq_cst), LDAR/STLR (seq_cst), CAS/CASP et LSE,
  et l'émulation LDXR/STXR et LDXP/STXP par CAS sur la valeur lue (`runtime/cpu/cpu.h`).
- Les fonctions sont nommées par `orbitals-frame-report.exe --stack` (`ec65fcb`), lancé chez le joueur sur logs81
  (frame_report du 27/11/2026) :
  - `main+0x89ac8` est une attente libc++ avec échéance. La boucle relit l'octet `[x19+0x10]` (`ldaprb`) et continue
    tant que son bit 0 est à 1. Elle compare `steady_clock::now()` à l'échéance, puis appelle
    `pthread_cond_clockwait(x19+8, mutex, CLOCK_MONOTONIC, &abstime)`. Sa fonction utilise
    `LowLevelTasks::FOversubscriptionTls`.
  - `sdk+0x173970` est le `pthread_cond_clockwait` de musl. Il passe `cond+4` comme variable de condition SDK, donc
    la clé du noyau est `objet+0xc` et l'octet testé est `clé+4`. Dans logs81 : clé `0x5a009f1e4`, objet
    `0x5a009f1d8`.
  - `main+0x24a0f0` (l'appelant, via `main+0x3bfec` qui passe un délai en double, `d8`) utilise
    `Runtime/Core/Private/Tasks/TaskPrivate.cpp` : c'est l'attente d'une tâche Unreal (`UE::Tasks`).
  - Les deux horloges de cette attente (`steady_clock::now` et l'horloge monotone de musl) sont les nôtres et
    concordent (`ov_time2.c` ; les pointeurs de musl n'ont été remis qu'au démarrage, logs81).
- Le RenderThread attend donc la fin d'une tâche que personne n'a terminée, ou dont la fin n'a pas été notifiée. Le
  dernier signal sur la clé est arrivé 1 ms avant le début de l'attente.
- **Diagnostic suivant (`81c27bf`) :** au vidage des threads, chaque attente de variable de condition
  donne le délai demandé à `svc 0x1C` (`timeout asked`) et les mots invités autour de la clé, avec l'octet `clé+4`.
  - Délai borné dépassé : le défaut est chez nous.
  - Pas de délai : le jeu attend sans limite.
  - Octet à 0 : la tâche est finie et le réveil a été manqué (une notification juste avant l'attente).
  - Octet à 1 : la tâche n'a jamais été terminée (file de tâches ou réveil des workers).
- logs83 (`81c27bf`, environ 4 min, fermeture normale) : pas de gel. Le diagnostic attend le prochain.
- 27/11/2026 : avec `81c27bf`, le joueur dit que tout est réglé (gel, rond bleu, lignes grises compris) et passe à
  Steam Remote Play Together ([steam-remote-play-status.md](steam-remote-play-status.md)). Le gel venait 2 parties sur
  5 : le diagnostic `81c27bf` reste dans le build jusqu'à ce que plusieurs parties sans gel le confirment, ou qu'un gel
  le fasse parler.

**Constatés, pas encore étudiés**

- Un rond bleu vif au-dessus du personnage de droite, dans le couloir de la colonie (capture de logs79). Il n'est pas
  dans l'image du dump de la même partie : intermittent. Peut-être le même mécanisme de texture reprise ; à revoir avec
  `e30dd58`.
- De longues lignes grises dans le couloir de la colonie (capture de logs78), probablement des particules mal placées.

**Online Play (27/11/2026) :** le premier test était fait avec l'ancien exécutable (`g81c27bf` dans l'en-tête du log), donc
sans les lignes `online:`; à refaire avec `5ba7f29` ou plus récent. Détails dans
[steam-remote-play-status.md](steam-remote-play-status.md). Le mode « Partie locale » avec une seule manette ouvre déjà
le choix « Joueurs locaux / Steam Remote Play Together ».

**Confirmé en jeu (27/11/2026, `d116ac3`) :** « Partie en ligne » ouvre la liste d'invitation Steam; le joueur dit que ça
fonctionne. Online Play par Remote Play Together est donc terminé (option 1). Le log montre que le déclencheur est `nifm::HandleNetworkRequestErrorResult` (appelé depuis `main+0x175ac`); l'appel du compte n'arrive jamais.

**Gel « GameThread timed out » (27/11/2026) :** le joueur dit que le gel a disparu (builds `81c27bf` à `d116ac3`). Aucun gel
observé depuis, donc le diagnostic `81c27bf` n'a pas parlé. Cause non établie : le gel venait 2 parties sur 5, ce qui
laisse la disparition possible par chance. Le diagnostic reste dans le build ; s'il ne se déclenche pas dans les
prochaines parties, il peut être retiré avec `c03f2a0`.

**Rond bleu (27/11/2026) :** le joueur dit qu'il a disparu. Il était intermittent et absent du dump de la même partie ;
probablement le même mécanisme de texture reprise, corrigé par `e30dd58` (non prouvé). À rouvrir s'il revient.

**Lignes grises du couloir (27/11/2026) :** le joueur dit qu'elles ont disparu. Cause non établie (particules mal placées
supposées) ; à rouvrir si elles reviennent.

**Renommage en Orbitals Together 0.1.0 (27/11/2026, `b820b6c`) :** programme `orbitals-together.exe`, version 0.1.0, artefacts
`kiro-orbitals-together-*`. `orbitals.ini`, `ORBITALS_*` et les dossiers gardent leur nom. Installation propre testée par
le joueur avec le paquet complet du run 45922596808 : tout est bon. La bibliothèque `orbitalgame.dll` est liée au nom de
l'exe, donc un changement de nom de l'exe demande de refaire le setup. Prochain sujet : le lanceur (vidéo du joueur).

**Lanceur et menu en jeu (27/11/2026, `129cf31` à `3868cc3`, confirmé par le joueur) :** onglet Astuces retiré (lanceur et
menu F1) avec ses réglages (`ORBITALS_TURBO`, `ORBITALS_TURBO_SPEED`, `ORBITALS_SEED`, `ORBITALS_FREEZE_KEYS` supprimés du
runtime ; la pause du tube de contrôle reste). Lanceur : fond `background.png` et logo/icône `drapeau.jpg` intégrés à
l'exe (`runtime/ui/launcher/images/`, libres de droit selon le joueur, exception notée dans AGENTS.md), entrée Mods et
mention « Votre propre copie du jeu » retirées, « Fichiers du jeu prêts (Orbitals Deluxe Edition 1.0.5) » en bas à
gauche, au-dessus de la bannière du fond, comme la maquette du joueur. Menu en jeu en bleu au lieu de vert.

**Deux manettes locales lancé par Steam (27/11/2026, `2106b33`, confirmé par le joueur) :** Steam Input ne montrait les
manettes que comme manettes virtuelles Steam, et une manette virtuelle de l'hôte ne pouvait être que le joueur 1. Sans
manette vue directement, chacune prend maintenant le joueur libre suivant (`input.c` `scan_pads`).

**Traductions (27/11/2026, `a6b9009`, confirmé par le joueur) :** les 20 langues sont complètes (491/491,
`tools/i18n/catalog.py status`). Les 5 textes qui manquaient hors français (description du jeu en LAN, aide des
fichiers du jeu, erreur de version, les deux messages de Partie en ligne) ont été écrits par l'agent, non relus par des
locuteurs natifs.

**Fenêtres noires au lancement (27/11/2026, `cccc95e`, confirmé par le joueur) :** les outils Python du lanceur
(`lastrun.py` et `update.py` au démarrage, setup, mods, mise à jour) ouvraient chacun une console. `launcher_process`
(`launcher_setup.cpp`) les démarre avec `CREATE_NO_WINDOW` sous Windows.

**Version publique 0.3.0 (27/11/2026) :** dépôt public `sinedgiveaways/Orbitals-Together` (créé d'abord sous le nom `Obitals-Together`, renommé ; GitHub redirige l'ancien nom, que le lanceur 0.3.0 utilise encore) (code du tag `v0.3.0`, README en
anglais et en français, workflow **Publish release**), release https://github.com/sinedgiveaways/Orbitals-Together/releases/tag/v0.3.0.
Seuls les builds déclarés définitifs par le joueur y sont publiés ; les tests continuent ici.

**Ménage (27/11/2026) :** supprimés à la demande du joueur : restes du retrait de MKW et migration des anciens réglages,
puis toute la gestion des mods (page Mods du lanceur, `mods.cpp`, `tools/mod/`, superposition des mods dans
`romfs.c`, réglages `ORBITALS_MODS*`, 34 textes). Le générateur garde `--mods`/`--image` jusqu'au prochain changement
de `recomp/` (voir recomp/README.md). Gardés : les diagnostics du gel, le code Linux, les outils de rapport.

**Partie en ligne par navigateur (27/11/2026, confirmé par le joueur avec le build `2017775` : « tout fonctionne ») :** choix du joueur : Steam Remote Play Together reste pour la
Partie locale, la Partie en ligne lance un stream vers le navigateur de l'ami par un tunnel Cloudflare
(`runtime/stream/`, adapté de MTF Recomp, MIT) : VP8 + Opus, manette/clavier/tactile de l'ami en joueur 2.
`cloudflared` 2026.11.2 est téléchargé au premier lancement (sha256 vérifié). À valider : lien copié, image, son,
manette de l'ami, latence. Les README d'Orbitals-Together disent encore que Partie en ligne ouvre Steam : à corriger à
la prochaine publication.
Build `2017775` : le lanceur accepte de nouveau l'`orbitalgame.dll` de la 0.3.0 (un commentaire de `gamelib.h` avait
changé `RT_GAME_ID` dans `d22d99d`) ; le joueur confirme qu'il fonctionne avec le seul exe remplacé.
Build `4758633` (confirmé) : la manette Xbox de l'ami fait A avec A (la page mappait toutes les manettes par
position, à la Nintendo) ; elle suit le réglage « Disposition des boutons » de l'hôte, boutons tactiles en positions Xbox.

**Version publique 0.4.0 (28/11/2026) :** publiée sur Orbitals-Together (tag `v0.4.0` ici, `704c61e`) :
https://github.com/sinedgiveaways/Orbitals-Together/releases/tag/v0.4.0. Partie en ligne par navigateur, manette de
l'ami selon la disposition de l'hôte, mods retirés. Fonctionne sur les fichiers préparés par la 0.3.0. Note : pousser
un tag `v*` sur Orbitals-Together lance déjà **Publish release** ; ne pas le relancer à la main.

**Version publique 0.5.0 (29/11/2026) :** publiée sur Orbitals-Together (tag `v0.5.0` ici, `334afd6` ; là-bas
`14afeb2`) : https://github.com/sinedgiveaways/Orbitals-Together/releases/tag/v0.5.0, zip sha256
`ab1c1aeac19b11935ac21fcf28eff1ce2f42a25540b20f88b0ba910f78501753`. Plantage main+0x452f240, vue jaune du canonnier et
traînées du champ d'astéroïdes corrigés ; option pour passer les logos. Demande une nouvelle préparation (code du jeu
et shaders), que l'écran de démarrage lance seul après la mise à jour.

**Décor manquant, une fois (29/11/2026, `fd6c046`) :** mission « Entrer dans l'astéroïde géant », les deux vues
montrent personnages, objets et interface dans un brouillard brun, sans le décor ; le log ne signale rien (28-30 fps,
aucune erreur de shader ni de texture). Après relance du jeu, le décor est là. Pas reproduit ; s'il revient : dump à
ce moment (`dump dump_tex1 runs`), et savoir si la 0.4.0 l'a déjà montré (la correction des recopies du miroir,
`fd6c046`, est la dernière à changer ce que reçoit le miroir VRAM). L'option « Passer les logos » est vue active dans
ce log (`skip logos: ... replaced by an empty file`).
Première arrivée du propriétaire dans cette zone : aucune version plus ancienne ne peut servir de comparaison.

**Tester zone par zone (29/11/2026) :** pas de console de développement attendue (build Unreal de livraison). Le jeu
lit sa ligne de commande Unreal dans `rom:/UECommandLine.txt` (` -project="../../../Orbitals/Orbitals.uproject"`) ;
un premier mot qui n'est pas une option est la carte qu'UGameEngine ouvre au démarrage. `ORBITALS_START_MAP=<niveau>`
(`romfs.c start_map_init`) sert ce fichier avec le niveau en tête ; `iostore.py files <romfs> --ext .umap` liste les
niveaux de l'index des conteneurs. Non essayé en jeu ; l'état de l'histoire après un tel démarrage est inconnu.
Liste du propriétaire (29/11/2026) : `Orbitals-Switch2.utoc`, 34 191 fichiers, 428 `.umap`. Niveaux persistants
(`PL_*`) : `PL_Milestone`, `PL_TogenBossfight`, `PL_SettlementInterior`, `PL_AsteroidFields_Global_LGT`,
`PL_DeepMatterCaves_Hulk_Gravity` ; menu `P_FrontEnd`, `P_EngagementScreen` ; le reste (`LV_*_ENV/_LD/_LGT/_AUD/_VFX`)
sont des sous-niveaux chargés en flux. Chemin Unreal : `Orbitals/Content/X.umap` -> `/Game/X`. Premier essai :
`start_map = /Game/Orbitals/Maps/PL_Milestone`.
Résultats (29/11/2026) : la ligne de commande est lue (`start map: ...`, `fs open rom:/UECommandLine.txt -> 0`) mais
ignorée, le menu principal s'affiche (un build de livraison refuse la carte de la ligne de commande). En revanche un
`Unreal Engine/Engine/Config/UserEngine.ini` ajouté par `romfs_patches` (le jeu cherche ce fichier dans `rom:`) avec
`[/Script/EngineSettings.GameMapsSettings] GameDefaultMap=...` est lu : avec `PL_Milestone` le jeu démarre dans ce
niveau, mais vide (fond spatial, personnages gris en pose par défaut, ni décor ni interface : la logique de partie et le
chargement des zones ne se lancent pas) ; avec `Settlement/Interior/PL_SettlementInterior`, menus habituels puis la
sauvegarde. Le chargement direct d'un niveau ne donne pas de zone jouable : pour tester zone par zone, copies de
`profile/save`. `ORBITALS_START_MAP` (ligne de commande) ne servait pas : retiré à la demande du propriétaire.
**Points de reprise (30/11/2026) :** la sauvegarde `AutoSave` (GVAS 3, UE 5.6, `BP_OrbSaveGame`) garde
`LastCheckpointName` et `LastMainCheckpointName` (NameProperty, « Zone - Point »), les drapeaux d'histoire
(`GlobalFlagTags`) et les modules du vaisseau (`ModuleTags`). `tools/save/orbsave.py set` change le point : avec
« AsteroidFields - FirstArrival » au lieu de « AsteroidFields - DMCDoorFirstTime », Continuer place les joueurs à
l'arrivée dans le champ d'astéroïdes (essai du propriétaire). Suite : la liste des points (`iostore.py checkpoints`),
puis une page du menu F1 qui écrit le point dans la copie de travail de la sauvegarde (`save-tx`, fs_host.c) pour
un Continuer sans relancer le jeu.
Liste (30/11/2026, `iostore.py checkpoints`, tables de noms) : 118 points `On Checkpoint Loaded: X` sur toutes les
régions (champ d'astéroïdes, CargoShip, ShipGraveyard, FactoryTrench/FacTower, GravityHulk, PumpHulk, SecretGarden,
Settlement intérieur et extérieur, TogenBossFight, et des `DEV_...`), 21 drapeaux `GlobalFlags.*`, et un actif
`BP_Debug_LevelsAndCheckpoints`. Menu F1 > Avancé > Diagnostic : « Point de reprise (test) » (les noms de
`<dossier du jeu>/checkpoints.txt`) et « Mettre le point dans la sauvegarde » (`fs_save_set_checkpoint`, fs_host.c :
la copie de travail montée et la sauvegarde la plus récente).
**Confirmé en jeu (30/11/2026, `806900c`) :** le point choisi dans le menu, puis écran titre et Continuer, place les
joueurs à ce point sans relancer le jeu.

**Cœur de l'astéroïde (30/11/2026) : aplat orange, carrés d'ombre, 23-29 fps.**
- Orange (dump_orange1, `806900c`) : le haut de la vue gauche est un aplat orange déjà à la sortie du composite
  (`dc8d901c8e29b86e`, passe 566 ; la vue droite, passe 597, est normale). Ses entrées : S tex 5121 (écrite aux passes
  563 `d18042401d56bbea` et 565 `e76c749f0360779a`), T tex 2027 (translucides, passes 550-554 pour la vue gauche,
  premier fs `df6be28cf58def9e`), et une troisième, tex 1722 r11g11b10f plein écran (la 1x1 blanche de la mission
  d'avant). Suite : copies draw par draw de 550-554 et des passes 563/565.
- Ombres (dump_shadow1, vidéo) : de grands carrés sombres en damier sur le sol, qui suivent la caméra. Aucune passe ne
  dessine de carte d'ombre dans la trame ; les passes 436-441 (fs `f20a4a9373658c9c`, écrit `.ba` d'une cible plein
  écran, l'atténuation des lumières) lisent des profondeurs d16 128x128 (tex 4217) et 64x64 (tex 7538) en filtrage au
  plus proche, que rien n'écrit dans la trame : cartes d'ombre par objet mises en cache, dont le contenu serait perdu
  ou périmé chez nous. Suite : leur contenu (`dump_tex = 128x128,64x64`).
- Fluidité : 22,9 à 29,7 fps de moyenne par minute ; les pires images (70-110 ms) attendent les fences (66-103 ms),
  la replay prend 11 ms : l'attente du GPU domine.

**Chercher les défauts sans parcourir les zones à la main (30/11/2026, demandé par le propriétaire).** Les défauts
corrigés n'étaient pas propres à une zone (REDUX des voies sorties, recopies du miroir) : chercher les causes par
classe. (1) Détecteurs du runtime, désactivés par défaut : `ORBITALS_TRACE_UNWRITTEN=1` (texture échantillonnée sans
contenu jamais reçu : ni envoi, ni rendu, effacement, copie ou écriture, `vk_tex_slots.c`). (2) Tournée automatique :
`tools/run/tour.py` envoie au tube `checkpoint NOM` (nouveau), une séquence de touches vers l'écran titre et
Continuer, `fps` (nouveau : moyenne depuis le précédent) et `screen`, pour chaque point de `checkpoints.txt`, et écrit
`tour/tour.html`. À venir : d'autres détecteurs (valeurs non finies, un dessin qui couvre une vue d'une couleur).
Premier essai de `trace_unwritten` (30/11/2026) : 2 textures seulement, NVN format 0x1, 512x512, flags 0xc (trames
1259 et 3109) ; pas les profondeurs d16 des ombres, qui ont donc reçu un contenu. Séquence de la tournée :
`tools/run/tour-sequence-orbitals.txt`, tirée de l'enregistrement du propriétaire (PLUS, BAS x2, A, puis les A de
l'écran titre et de Continuer).
Mise au point avec le propriétaire (30/11/2026) : l'écran titre demande les deux manettes (« Rejoindre », « Prêt »),
B pendant le choix des personnages ramène aux menus, et les deux curseurs y partent du milieu (Maki à gauche pour le
joueur 1, Omura à droite pour le joueur 2). Avec `a444ee1`, Maki et Omura sont validés. Les points `DEV_`/`DEBUG`
sont exclus (`--dev` pour les garder). Un point raté laisse les suivants dans les menus.
**Première tournée (30/11/2026), 37 arrêts sur 79 :** bloquée à partir du 36 (choix des personnages), ratée au 18
(choix des personnages, le suivant repart) et au 27 (menu des paramètres : « Modifications non enregistrées »).
`--start N` reprend au N-ième. Constats : (1) `trace_unwritten` signale à chaque zone une texture 512x512 NVN 0x1 (r8),
flags 0xc, non miroir, échantillonnée sans contenu (32 fois) : une même classe partout ; la ligne dit maintenant si sa
mémoire contient des octets non nuls (contenu écrit par le CPU que l'image n'a jamais reçu). (2) Fluidité mesurée sur
10 s par arrêt : 8,0 (ColourHulk_CompleteBlueArea), 14,6-17,7 (FactoryTrench_Entrance, _PostElevator, _ReactorTube,
ColourHulk_CompleteRedArea, _Entrance, AsteroidFields FirstArrival, DMCDoorFirstTime, Second Arrival) ; ailleurs
20-30. (3) À voir : traînées verticales encore à « Asteroid Fields - From Push Hulk », vue gauche noire à
CargoShip_Obstacle et vues sombres à CargoShip_Pool/TopDown, niveau vide (personnages gris) à « Asteroid Fields - Second
Arrival » (avec espace : point qui demande sans doute un autre état d'histoire).
**Seconde tournée (arrêts 36-64) :** la texture 512x512 r8 (flags 0xc = IMAGE | COMPRESSIBLE, non miroir) a
150-175 Kio d'octets non nuls dans ses 256 premiers Kio à chaque zone, alors que l'image lue est à zéro : le contenu
écrit dans sa mémoire n'atteint jamais l'image. Correction : une texture non miroir que rien n'a jamais remplie prend
une fois les octets de sa mémoire à sa première utilisation (`unwritten_upload`, vk_tex_upload.c ;
`ORBITALS_UNWRITTEN_UPLOAD=0` pour comparer). Autres constats : traînées verticales multicolores en vol dans les champs
d'astéroïdes (SettlementExterior_Intro_PostCutscene02, PostDMC, PostFactoryReturn, PostFrozenDepths, PostSecretGarden ;
déjà à « From Push Hulk »), aplat orange sur la vue gauche à SettlementExterior_Intro, écran noir puis personnages gris
à GravityHulk_2D et _2D_End ; à partir de SettlementInterior_Intro_AfterFiresPutOut (55) la tournée reste dans une même
cinématique ; fluidité basse à SettlementExterior_PostDMC (10,2), _PostSecretGarden (12,4), _PostFrozenDepths
(13,2), SettlementInterior_PostFrozenDepths (14,3), PumpHulk_Entrance (15,8), _PostFactoryReturn (16,4).
Vérifié (01/12/2026) : la texture 512x512 et des 32x32 rgba16f (flags 0xc) reçoivent maintenant leur mémoire
(`never written: its storage uploaded`), plus aucune ligne `sampled with no content ever`. Mais tous les points
« not written » : après la cinématique bloquée, la sauvegarde n'a plus de `LastCheckpointName` (Unreal n'écrit pas
une propriété à sa valeur par défaut, None). Le runtime et `orbsave.py` l'ajoutent maintenant avant le dernier
« None » du niveau supérieur.
**Tournée SettlementExterior (02/12/2026, `711138a`) :** les 7 points sont écrits (`fs: checkpoint ... written`),
aucune texture échantillonnée sans contenu. Fluidité sur 10 s, avant puis après `unwritten_upload` : PostDMC 10,2 →
30,0, PostFrozenDepths 13,2 → 29,7, PostFactory → 30,0, Intro_PostCutscene02 → 27,3 ; restent bas PostSecretGarden
(12,4 → 14,5) et PostFactoryReturn (intérieur, 16,4 → 17,9). Les traînées verticales multicolores restent dans toutes
les zones de vol (PostCutscene02, PostDMC, PostFactory, PostFrozenDepths, PostSecretGarden), alors que celles de
« Fouiller le vaisseau abandonné » sont réglées depuis `fd6c046`. Intro tombe maintenant sur une cinématique : l'aplat
orange n'y est pas vérifiable. Le propriétaire, comparant avec une vidéo du jeu sur console (YouTube DjD22KTE3po,
« Orbitals - Full Game 100% Walkthrough »), juge ces traits verticaux normaux : effet du jeu, pas un défaut. Le test
`memory = import` est abandonné.
**Tournée AsteroidFields (02/12/2026, arrêtée par le propriétaire au 15e point) :** un arrêt sur deux finissait sur
le choix des personnages, jamais validé : chaque fois après un point sous 13 fps. Cause : `tour.py` attendait
ticks/60 secondes entre deux appuis, mais les ticks sont du temps de jeu (2 par image) ; à 9 fps chaque appui
partait trop tôt et son « dans N ticks » tombait avant le précédent (log : le second DOWN appliqué avant le premier,
les A du menu de pause mélangés). Correction : les appuis d'un groupe partent ensemble, chacun à la somme de ses
ticks, et la tournée attend dans `logs/orbitals.log` les lignes `input: script` de tous. Fluidité sur 10 s dans les
points atteints : 7,3 (FromMusicHulk), 8,8 (From Push Hulk, From Pump Hulk), 9,1 (EnteredDMC), 10,5
(Merchant Entrance), 11,8 (DMC), 12,3 (RoadToDMC) ; 27,8 à 30 à DMCDoorFirstTime et CompleteColourAndMusic (ce
dernier : écran noir, personnages gris, point qui demande un autre état d'histoire). Le champ d'astéroïdes est la
zone lente commune ; ses pires images attendent le GPU (fence/present), pas la replay.
**Seconde tournée AsteroidFields (02/12/2026, `ce035cb`) :** les 14 points arrivent en jeu, la correction des appuis
marche. Fluidité sur 10 s : 6,8 (From Pump Hulk), 7,0 (Second Arrival), 7,1 (CompleteColourAndMusic, FromColourHulk),
8,8 (FirstArrival), 9,1 (EnteredDMC), 10,5-12,1 (Merchant Completed, RoadToDMC, FromMusicHulk, DMC, Merchant
Entrance, MerchantPostEntrance), 14,8 (DMCDoorFirstTime), 27,7 (DMCAfterMerchant). CompleteColourAndMusic et Second
Arrival s'affichent bien cette fois. **Mais les deux tournées AsteroidFields tournaient en `memory = import`** (log :
`mem: mode import`), resté dans orbitals.ini depuis le test des traînées, mode connu pour 9-27 fps : leurs mesures de
fluidité ne valent rien. La tournée SettlementExterior (`mem: mode mirror`) reste valable. À refaire en mode miroir.
**Troisième tournée AsteroidFields (02/12/2026, mode miroir) :** 14 points en jeu, images sans défaut visible, aucune
texture lue vide. Fluidité sur 10 s : 15,1 (EnteredDMC), 17,8 (Merchant Completed, Second Arrival), 18,7 (RoadToDMC),
18,8 (FromColourHulk), 19,2 (Merchant Entrance), 20,0 (FromMusicHulk), 20,3 (DMCDoorFirstTime), 22,9
(MerchantPostEntrance), 24,7 (FirstArrival), 27,4-30 (DMC, From Pump Hulk, DMCAfterMerchant, CompleteColourAndMusic).
Pires images d'EnteredDMC : 50-97 ms d'attente fence/present pour 8-10 ms de replay : le GPU. Mesure suivante :
`pass_timing = draw` à EnteredDMC.
**pass_timing = draw à EnteredDMC (02/12/2026) :** 20,1 fps stables (1 % bas 18,7). Temps GPU mesuré par image :
17,4 ms dans les draws et dispatches (169 paires de programmes ; la plus chère, `e5fe077c…`/`93b54007…`, 3,1 ms pour
97 draws ; puis `c9b84ea9…` 1,5 ms, 63 draws ; `76e5a93b…` 1,1 ms, 213 draws), plus 3,45 ms hors draws (barrières
0,67, clears 0,22, « outside » 0,45) : ~21 ms sur 50. Le GPU est donc occupé moins de la moitié de l'image ; aucune
passe ne domine. Les 49-51 ms de « fence/present wait » des pires images additionnent PERF_FENCE (fence) et
PERF_DRAIN (le thread de rendu attend la replay, vk_backend.c) : ce n'est pas forcément le GPU. 359 requêtes
d'occlusion (samples-passed) par image. Mesure suivante : `trace_tl = 1` avec `trace = perf` (vk_timeline.c), la
chronologie de chaque image (soumission du jeu, enregistrement de la replay, GPU, fin vue), pour voir quelle étape
tient les 50 ms.
**trace_tl à « EnteredDMC » (02/12/2026) :** 28,6 à 30 fps tout le long, aucun point écrit dans ce log (Continuer sur
la sauvegarde laissée par la partie d'avant) : le lieu n'est pas sûr. Par image : 33,3 ms (le plafond de 30 fps,
intervalle de présentation 2), GPU occupé 11,9 ms, replay 9 ms de CPU et 24 ms au repos, le jeu soumet sa dernière
commande à 30,5 ms. Rien ne limite ici. À l'arrêt de la tournée (15,1) et pendant pass_timing (20,1 à partir de
l'image 3000, quand la scène passe de 20 à 174 passes et de 37 à 198 draws indexés par image), la scène était plus
lourde. Le propriétaire confirme le lieu : EnteredDMC. La scène lourde y tient donc 30 fps (replay 9 ms de CPU à
partir de l'image ~1800, GPU 12 ms). Les 20 fps de pass_timing sont le coût de la mesure elle-même (un timestamp par
draw : 21 ms de GPU contre 12 ici). Reste la tournée (15,1, une minute entière lente : 23,7 fps de moyenne et 295
images au-dessus de 50 ms) : elle arrive là après 4 autres chargements dans la même partie, ce lancement-ci en
premier. Hypothèse : quelque chose s'accumule d'un chargement à l'autre (la table des texel buffer views avait laissé
partir 32 768 vues à ce moment de la tournée, 1 024 ici). Test : jeu fraîchement lancé, `tour.py --only EnteredDMC` ;
30 fps = accumulation au fil des chargements ; ~15 = le chemin de la tournée lui-même.
Résultat (02/12/2026) : jeu fraîchement lancé, `--only EnteredDMC` : 29,4 fps (minutes entières à 28,8-29,4). Le chemin
de la tournée n'y est pour rien ; c'est l'ordre des chargements. Pas une simple usure : dans la tournée, From Pump
Hulk, plus tard, tenait 29,3. Les points lents (DMCDoorFirstTime 20,3, EnteredDMC 15,1) suivent d'autres points du
même astéroïde (DMC, DMCAfterMerchant). Hypothèse : en reprenant un point du même niveau, des sous-niveaux du point
d'avant restent chargés et la scène est plus lourde. Test : la tournée AsteroidFields avec `pass_timing = 1` (deux
timestamps par passe, presque gratuit) et `vram_log = 600` : passes et draws par image à chaque arrêt, à comparer
avec EnteredDMC lancé seul (174 passes, 198 draws indexés par image). Plus de passes et de draws = scène plus lourde ;
autant = un coût du runtime qui grandit (mémoire, vues).
**Tournée AsteroidFields avec pass_timing = 1 et vram_log (02/12/2026) :** l'hypothèse de l'ordre tombe. EnteredDMC
tient 28,3 cette fois (15,1 la fois d'avant, au même rang) ; d'autres points sont lents : From Pump Hulk 14,1 (29,3
avant), Second Arrival 14,5, RoadToDMC 16,6, Merchant Entrance 17,9. Second Arrival et CompleteColourAndMusic montrent
la même scène, au même nombre près (198 draws indexés, 397 dispatches, 173 passes par image) : 12,5 ms de GPU au
premier arrêt, 30,0 ms au dernier. Chaque passe et chaque programme compute est plus lent du même facteur (passes
1920x1080 5,5 → 17,2 ms, compute 15597 0,91 → 2,27, clears 0,05 → 0,30). La scène n'est pas plus lourde ; le GPU va
moins vite. Ça varie dans la partie, sans monter toujours (FromColourHulk 11,4 ms pour 160 draws après les 26 ms de
From Pump Hulk). Mémoire : toutes les pools ont leur miroir (aucune « stays imported »), heap0 3,6 Gio stable, les
textures en mémoire propre. Un ralentissement uniforme et variable ressemble à une horloge du GPU qui baisse (gestion
d'énergie du pilote) ou à un autre programme qui se sert du GPU. `tour.py` écrit maintenant `tour\gpu.csv`
(nvidia-smi : horloges, charge, puissance, température chaque seconde) et `tour\times.txt` (heure de chaque mesure).

**Résolution de sortie native 1440p/4K (28/11/2026, en cours) :** idée d'OrbitalsPCRecomp (AGPL, idées seulement) : le jeu
fixe sa sortie TV à 1920x1080 dans son code (un parseur de résolution) et via les services d'affichage. Étape 1 :
`orbitals-frame-report.exe --resolution` chez le joueur pour trouver, dans notre build, où ce 1920x1080 est choisi.
Rapport du 28/11/2026 : le jeu n'appelle pas `nn::oe::GetDefaultDisplayResolution`. Son code de démarrage Switch 2
(`main+0x14030`) lit `-ResX=` / `-ResY=` dans `nn::os::GetHostArgv`, son GameEngine (`main+0x2d73930`) lit `ResX=`, et
`r.SetRes` est analysé par `main+0x34cab70` qui appelle `main+0x35d2360`. Essai `65acb81` (GetHostArgv renvoie
`-ResX=3840 -ResY=2160`) : l'image reste 1920x1080 agrandie par FSR et un canapé de la colonie a des rayures d'une
autre texture ; retiré (`bf06f6d`). Étape suivante : le rapport lit entiers `main+0x35d2360`, `main+0x34cab70` et
l'échelle graphique gardée à `[objet+0x1168]` (`nn::oe::GetCurrentGraphicsScale`, 10 chez nous) avec ses lecteurs.
Rapport 2 : l'échelle graphique n'est lue qu'à `main+0x53485c`, comme index d'une table de flottants (`main+0x77c9f2c`)
qui multiplie une valeur posée ensuite dans une variable de console (pourcentage d'écran probable) : elle règle la
résolution 3D interne, pas la sortie. Avec 10 (ce que nous renvoyons, d'après les notes d'eden-nx2), l'index peut sortir
de la table. Rapport 3 : la table, les textes et le parseur `main+0x35d2360`.
Rapport 3 : la table a 3 facteurs {1.0, 0.88, 0.84} ; avec 10 le jeu lisait 4e-39 et posait un pourcentage d'écran de
4e-37 (cvars lues par `main+0x534ab0`, défaut 100). Correction : `GetCurrentGraphicsScale` renvoie 0 (facteur 1.0), à
vérifier sur une capture. `main+0x35d2360` est `FParse::Resolution` (cherche le `x`, lit largeur et hauteur) : une
vraie sortie 4K demande de modifier son résultat par un patch du code du jeu (`recomp/patches-v1.txt`), donc une
nouvelle préparation.
Test de `384d0ec` (28/11/2026) : `oe: GetCurrentGraphicsScale -> 0` dans le log, canapé normal (les rayures venaient de
`-ResX`), pas de gain de netteté mesurable (perte d'un aller-retour 1080 : 0,78 contre 0,87 avant, scènes différentes),
27,7 fps de moyenne. La moitié droite de la capture est toute rouge : l'éclairage d'une alarme du jeu (confirmé par le joueur).
Sortie 4K native, abandonnée par le joueur (28/11/2026) ; pour qui la reprendrait : patcher `FParse::Resolution` (`main+0x35d2360`) demande un crochet vers le runtime à son
entrée ou à ses écritures de `OutX`/`OutY` (le mécanisme de la page de patch, comme `orbitals-readback-probe`), une
nouvelle préparation à chaque essai, et il faut d'abord savoir quel appelant donne la sortie TV.

**Plantage `main+0x452f240` (29/11/2026, version 0.4.0, 2 parties sur 2) :** `rt_dispatch: no function at guest pc
main+0x452f240: not a function start (lr main+0x3814db4)`, vers la frame 3000, juste après la première vibration. La
découverte des fonctions du générateur (`recomp/gen.py discover`) a manqué ce début de fonction (appel indirect, comme
`main+0x4137a50` corrigé par `dde85ef`). `frame_report --miss` (double-clic) montre les mots et le code autour des deux
adresses pour choisir la règle à ajouter ; la correction demandera une nouvelle préparation.
Rapport : `main+0x452f21c` fait `adr x4, main+0x452f240`, un appel terminal `b`, puis du remplissage ; la fonction
`main+0x452f240` se termine par un `br` 14 mots après l'ADR, et la règle des tables de saut (un ADR suivi d'un `br` à
moins de 16 mots) l'avait écartée. Correction dans `discover` : le `br` doit précéder tout B, RET ou remplissage
(`tests/test_discover.py`). Demande une nouvelle préparation.
**Confirmé en jeu (29/11/2026, `9c6cbe4` après nouvelle préparation) :** plus de plantage à cet endroit (30 s jouées
au-delà, 29,8 fps). Nouveau défaut vu dans la même partie, mission « Fouiller le vaisseau abandonné » : la moitié du
canonnier (joueur 1, à gauche) devient jaune vif avec les astéroïdes en silhouettes rouges, l'image 3D figée de
67,1 s à 71,2 s puis encore 72,7 à 73,4 s de la vidéo, l'interface continue normalement ; l'autre moitié est normale.
Le log ne signale rien (aucun programme sans SPIR-V). La vidéo console du joueur (même mission, chaîne BeardBear) ne montre jamais ce jaune : défaut probable. Étape
suivante : un dump de l'image pendant le jaune (commande `dump dump_yellow runs` par le tube de contrôle).
**Deux dumps pendant le jaune (29/11/2026) :** le jaune apparaît au composite des translucides, fs `dc8d901c8e29b86e`
(passe 563 d'un dump, 583 de l'autre ; vue gauche, vp 0,0 960x1080 ; la passe d'avant est normale). Décompilé
(spirv-cross) : sortie = `T.rgb + S.rgb * T.a` (texture blanche 1x1 en facteur, décalage de distorsion lu dans une
texture 1x1 nulle), avec S la scène (tex 19238, normale dans le dump) et T le tampon des translucides (tex 3802,
`0xf45290000`). Le même programme sur la vue droite (passe 595), avec les mêmes textures, donne une image normale.
Le jaune vient donc de T sur la moitié gauche, écrit par les passes 546-550 (vue gauche, 74 draws de 17 programmes,
tous aussi employés par la vue droite) ; `runs` n'a copié que la première (546, normale). Étape suivante : un dump draw
par draw de ces passes (`dump_draws = 937d0a5cde4a65ea`, premier programme de la passe 546, avec `dump_ubo = 1`).
**Dump draw par draw (dump_yellow3, 29/11/2026) :** le jaune arrive d'un coup au draw 85 de la vue gauche, un rendu de
particules maillées Niagara (vs `27981a04b97d76f5`, fs `eadd14f97150dcd0` : couleur unie de la particule, sans
texture), indexé et indirect : 2 616 indices et **21 instances**. Le même émetteur, avec les mêmes données de
particules (tampon de 150 flottants, 5 particules : composantes rangées par 5), est dessiné avec 5 instances sur la
vue droite (draws 216 et 217), et le second émetteur de la vue gauche (draw 86) aussi. Les instances 5 à 20 lisent
d'autres composantes comme positions et tailles : un maillage géant couvre la vue. Le nombre d'instances vient du
tampon des compteurs GPU de Niagara (`0xfdf485300`, r32ui), écrit dans la trame par quatre dispatches seulement
(passes 341-344 : `b39f63cc7848e8c3`, `d4f5b812a628580e`, `36fca3cc0e05ef63`, `35b5178ef8970121`) ; le dernier fait,
par tâche de 20 octets (`0xfdf425300`), une somme préfixe des indicateurs de visibilité par particule (`0xfe5ba0000`,
écrits par `79eebdd7dc41d458`, passe 340) et range le total à l'argument « instances » de la tâche. Étape suivante :
copier les tampons de ces cinq dispatches (option `cs` du dump) pour refaire le calcul hors ligne et voir si ce sont
ses entrées (tâche, indicateurs) ou son résultat qui sont faux.
**Cause trouvée (dump_yellow4, 29/11/2026) :** cette fois 17 instances pour 5 particules. Refait hors ligne avec les
tampons copiés, le dispatch des arguments (`35b5178ef8970121`, passe 373) est juste : il recopie la valeur 17 que la
simulation `36fca3cc0e05ef63` (passe 372) a écrite dans l'emplacement de l'émetteur (`0xfef6b0000[0]`, 0 avant elle).
Celle-ci ajoute le compte de chaque voie par un atomique par warp quand l'adresse est la même (MATCH.ALL, REDUX.SUM,
RED de la voie élue). Le programme a des BAR : les voies au-delà du nombre de particules, sorties par un EXIT prédiqué,
continuent comme « exited » (`Builder.zombie`) ; leurs atomiques et leurs votes étaient déjà écartés, mais pas REDUX
ni MATCH, et leur valeur entrait dans la somme. Correction dans `sm86/translate/glsl/thread.py` : une voie sortie
donne l'élément neutre à REDUX (0, ~0, min ou max selon l'opération) et ne compte plus dans MATCH. Demande une
nouvelle préparation (traduction des shaders).
**Confirmé en jeu (29/11/2026, après nouvelle préparation) :** plus de jaune. Reste un autre défaut, déjà là avec le
jaune : de grandes traînées multicolores (orange, bleu, blanc) traversent les deux vues dans le champ d'astéroïdes.
Dans dump_yellow3, elles arrivent d'un coup au draw 62 de la vue gauche : des sprites Niagara (vs
`c7b43b7f3893e0b5`, fs `f620a9ab984a4550`), indexés et indirects, 6 indices et 18 instances comme les dix autres draws
de la même paire, qui restent discrets. Le nombre d'instances est donc bon ; ce sont les données des particules :
le tampon de flottants de ce draw (`0xfd749ac00`, lu en texel buffer) contient des valeurs sans rapport (1,8e34, NaN,
3 297 946, 42,07, 34,07 en alternance avec -0) après la première composante, quand ceux des voisins sont propres.
Hypothèse : le jeu réécrit ce tampon (données de particules simulées sur le CPU, renvoyées chaque trame) avant que
le GPU ne le lise ; les snapshots de `vk_usnap.c` ne couvrent que les uniform blocks, pas les texel buffers. Test :
`replay_async = 0` (la replay enregistre au submit, sur le thread du jeu, qui prend moins d'avance).
Résultat : « un peu mieux », pas réglé. **dump_streak1 (29/11/2026, copie CPU à l'enregistrement, `cc7193e`) :** pour
chaque draw, les octets de guest memory à l'enregistrement et ceux du GPU après le draw sont identiques : rien ne
réécrit ces tampons entre les deux, l'hypothèse de course est fausse. Les traînées viennent des draws de sprites
`f620a9ab984a4550` 163 et 165 et de `f795832066cde777` 172 (vue gauche ; 63, 65, 72 pour la droite, mêmes données).
Lues comme le VS les lit (composante c à `c * 64 + index trié`, offsets de c6), les positions sont saines ; les
composantes 35/44 et 29/38 (deux paires égales, lues par le VS : rangées 10 et 13 de c6, vitesse et sa copie
probablement) valent 0 dans les émetteurs propres et des déchets dans ceux des traînées (1e25, -inf, 3,02e16,
-19 344 086, 22 794,8, les mêmes valeurs d'un émetteur à l'autre) : des octets d'autres données dans un tampon que le
CPU remplit. Hypothèse : une recopie GPU vers guest memory (write-back) arrive dans une mémoire que le jeu a déjà
réutilisée pour les particules. Test : `wb_merge = none`.
Résultats (29/11/2026) : avec `wb_merge = none`, plus de traînées, mais un petit astéroïde qui explose s'affiche mal
et le jeu a gelé (les recopies fusionnées des shaders sont nécessaires) ; avec `shadow_cpu_wins = 1` (le dernier
écrivain garde l'octet, défaut sous Linux, pas sous Windows), la moitié des traînées disparaît mais l'écran reste
rouge en permanence. La recopie fautive est donc une recopie fusionnée, et laisser gagner le CPU partout est trop
large. Diagnostic `ORBITALS_WB_CONFLICT=1` (`vk_mem_merge.c`) : une ligne `wbconf:` par recopie qui trouve des octets
changés à la fois par le GPU et par le CPU, à croiser avec les adresses d'un dump de la même partie.
Logs des deux essais : avec `wb_merge = none`, le « gel » est un abandon du jeu (`GameThread timed out waiting for
RenderThread`, 287 s) après que le GPU s'est arrêté à la fence 59 994 ; avec `shadow_cpu_wins = 1`, pas d'abandon,
73 285 recopies fusionnées en 600 trames (219 Mio écrits en guest memory), aucune copiée entière.
**dump_streak2 + `wb_conflict` (29/11/2026) :** 54 lignes `wbconf:` sur toute la partie, aucune entre les trames 1876
et 4403, alors que le dump (trame 3174) a des traînées : le CPU ne réécrit pas ces octets, la règle « dernier
écrivain » ne peut donc pas les protéger. Les tampons de particules abîmés (`0xf9abcad00`, `0xfcd344c00`,
`0xfcd2b2600`, `0xfd2836200`) sont écrits par le GPU : des simulations Niagara GPU (`7be4efdf1fd1cd3a`, un groupe, et
`8565c0bec0a2b25c`, deux groupes, avec BAR et `imageStore` dans le texel buffer de flottants). Le GPU lit l'état de
la trame d'avant et écrit le nouveau ; les recopies fusionnées et la synchronisation du miroir VRAM font l'aller-retour
de ces octets. Test sans miroir : `memory = import` (le GPU lit et écrit la mémoire hôte directement, comme la console
une seule mémoire ; plus lent).
**Cause trouvée (29/11/2026) :** avec `memory = import`, plus de traînées, explosions normales, pas de rouge ni de gel,
mais 9 à 27 fps : le miroir VRAM est en cause. Ses recopies fusionnées (`wm_done`, `vk_mem_mirror.c`) écrivent la
guest memory par `memcpy` sur le thread de complétion, et le write watch de l'OS les comptait comme des écritures du
CPU : la synchronisation suivante du miroir renvoyait ces pages, avec les octets de la soumission recopiée, par-dessus
les plus récents que le GPU avait écrits depuis dans le miroir. Les tampons des simulations Niagara GPU, relus et
réécrits à chaque trame, récupéraient les flottants d'une autre trame ou d'un autre émetteur. Correction
(`vk_mem_host_wb_begin` / `_end`, `vk_mem_gen.c`) : avant les copies, les écritures antérieures de ces pages sont lues
et marquées CPU ; après, le write watch est relu et remis à zéro et les plages marquées comme écriture GPU, que le
miroir ne renvoie pas (comme les recopies entières, faites par copie GPU).
**Confirmé en jeu (29/11/2026, `fd6c046`, exécutable seul) :** plus de traînées, explosions normales, 27 à 30 fps
comme avant. Les deux défauts de la mission « Fouiller le vaisseau abandonné » (vue jaune, traînées) sont réglés.

**Diagnostics à retirer quand ils ne servent plus :** `ORBITALS_OCCLUSION=visible` (`68d2a22`), le log des écritures
dans une copie transitoire (`97bc308`), les notes de signal des variables de condition (`c03f2a0`, utile tant que le
gel n'est pas résolu).
