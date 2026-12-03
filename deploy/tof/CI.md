# ToF image qualification and private publication

The public `RiscRTE-System-Apps` repository owns source qualification. The
private `BiomeRTE-Container-Registry` repository owns GHCR publication. Its
`publish-qualified-main.yml` workflow is the sole container publisher; this
repository's `tof-container.yml` has read-only permissions and cannot publish
packages.

## Exact source qualification

`source-lock.json` pins the runtime, tests, image inputs and BiomeRTE host
I/O client. The client at commit
`26551e7b6acc9b3ed85370883d532b328f804f90` supports independent metadata
streams for additional robots. A deployment can enable one with
`--observe-robot spider` and register the corresponding native state directory
under `robot_vision_directories.spider` on the host bridge. The coordinator
reports each configured robot under `/readyz` → `robots`.

The qualification harness verifies committed file hashes, creates exact Git
archives for the ToF package and pinned shared client, selects the immutable
base platform manifest, builds and checks OCI and common release labels, runs
`--help` and the complete runtime test suite in a read-only 512 MiB container
with no network or live mounts, then saves the image and its SHA256. Only an
isolated `/tmp` tmpfs is writable. Pull requests build their actual head commit
so image provenance names a fetchable branch commit rather than an ephemeral
merge revision. Main pushes and manual runs build their exact event commit.
The image default remains inert preparation; no live service or device
operation is started.

Every source workflow run uses separate native GitHub AMD64 and ARM64 runners.
Each checks its actual Docker platform, selects the matching fixed base
manifest, and runs the complete isolated suite. Other platforms fail
explicitly. Linux/arm/v7 remains unqualified. A runtime or dependency change
must deliberately update the source lock and repeat qualification.

The output includes `images.lock.json` with schema
`biomerte-container-release/1` and image ID `tof-coordinator`. The shared
BiomeRTE `images.py verify`, `combine`, `publish` and `render` commands accept
this lock; the named-context ToF builder adds no second publication tool.
`image-receipt.json` retains the secondary core source, base manifest, exact
source archive hashes and test results. Local qualification exports a
Docker-loadable archive for offline transfer.

This public repository's Actions artifacts retain only image/source receipts,
common locks and build/test logs for seven days. They never upload the binary
image archive, Docker configuration, native state or credentials.

## Private GHCR publication

The authoritative publisher is:

<https://github.com/michaelrolphone-cmyk/BiomeRTE-Container-Registry/blob/main/.github/workflows/publish-qualified-main.yml>

It selects an exact source revision with successful main-branch source
qualification. It checks out that revision, uses its pinned shared host
client, and builds and qualifies both `linux/amd64` and `linux/arm64` images
inside the private publishing job. Cross-platform execution uses explicit
ARM64 emulation. The publisher verifies the resulting archives and pushes
those same tested images, without rebuilding between qualification and push.
The package is:

    ghcr.io/michaelrolphone-cmyk/tof-coordinator

The private publisher alone receives `packages: write`. Checkout credentials
are not persisted, and registry credentials are not passed to Docker builds
or isolated test containers. No user token or registry secret is added to
this public source repository.

The common release utility gives each platform a source-commit tag and records
its confirmed immutable registry digest. Before the first push, the GHCR
helper requires an existing package to be private, or verifies the private
publishing repository before first creation. It checks the resulting package
visibility after publication. These checks concern software distribution and
do not process time-of-flight sensor measurements.

The public source workflow previously tried to create this private package
from a public repository. Its preflight rejected that configuration.
The public publishing job has been removed so first creation and later
publication use the same private repository.

Both platform archives stay on the private job's ephemeral runner. Each target
retains its checksum-verified release lock; the final publication report records
the complete pair of immutable registry references. Publication requires exactly `tof-coordinator` for
`linux/amd64` and `linux/arm64`; each secondary core source proof, image
receipt and successful test result must match the checked-out source lock.
The common publisher verifies loaded image provenance before its first push.
Confirmed pushes retain immutable digest receipts. Image binaries are
distributed through authenticated GHCR pulls, not public Actions artifacts.

`service.prepared.json` remains inert and outside the live service catalog.
Publishing this image does not grant ToF ownership, transfer state, or activate
device output. Native ToF remains the production owner until the separate
checkpoint, pending-command custody, native-reader and output-fence handoff
described in `README.md` has been qualified. Private pulls on a Mac or Pi
require appropriately scoped host credentials; publication alone does not
establish those credentials or physical-host compatibility.

## Qualification progress and completion

The qualification harness waits for actual subprocess completion, without
fixed wall-clock cutoffs. ARM64 emulation can take longer than a native run.
Build, help-smoke and verbose unittest output streams immediately to the
Actions log and flushed stage logs. A nonzero exit fails qualification;
partial output remains available for diagnosis. The complete runtime test
suite and its network, filesystem, memory, CPU and process isolation remain
unchanged. Subprocess checks cover live log visibility before child exit and
retained stdout/stderr plus the actual failure exit code. Workflow contract
checks verify both native platforms, exact source selection, read-only
permissions and metadata-only artifact retention.
