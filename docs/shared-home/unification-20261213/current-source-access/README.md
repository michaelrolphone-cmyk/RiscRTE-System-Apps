# Bounded newer X4 source check

The [exact-ref review](x4-125-receipt.json) examines X4 commit
`a19a41e8b2128b11d438fba0d0a0b9ea3a8bf15d`, the newer 0.1.125 bench recipe,
its directly referenced 0.1.124 baseline and its pinned application catalog.

The newer recipe rebuilds Files 1.5.39 and Runtime 0.4.16. Its paired-image
check allows only Files ELF/manifest and cohort metadata to change in the app
payload; it preserves the same Settings and Battery executables. The 0.1.124
baseline explicitly leaves the retained payloads' historical producer
reconstruction unestablished. Its top-level source pin is not evidence that
it rebuilt every retained application.

The pinned eighteen-app catalog omits Settings/Battery and retains the earlier
Calculator and Stopwatch selections. This concrete newer source lead therefore
does not close either remaining original-symbol gap or supply an already shared
current selector. The receipt lists thirteen exact source URLs, Git blob IDs,
hashes, selected payload identities and the bounded conclusions. It makes no
claim that all possible repositories or private source have been exhausted.
No build, workflow, original map, selected image or device was changed by this
review.
