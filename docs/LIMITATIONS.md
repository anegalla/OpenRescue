# Recovery limitations

OpenRescue is an experimental signature-carving application, not a universal undelete tool.

## What signature carving can do

Carving scans bytes in a selected disk-image file, or a mounted Windows drive-letter volume opened read-only, for known patterns and lists candidate ranges for review. It writes only candidates the user selects. It may help locate unfragmented content when the relevant start/end markers remain intact. Even then, markers can occur in unrelated data and a candidate may be corrupt. Windows raw-volume access usually requires running OpenRescue as administrator; only fixed or removable volumes with drive letters are listed.

The separate existing-file search checks names/extensions and file sizes in selected folders/drives. It does not read contents, copy results, or recover deleted data. Result paths and scan metadata are stored in a temporary local database during the session; large searches can consume temporary disk space. Normal app shutdown removes the database, but a crash may leave it behind.

## What it cannot currently do

- Enumerate or scan whole physical disks and unmounted partitions.
- Provide Windows drive recovery without sufficient permissions to open the selected volume read-only.
- Read deleted-file records or recover original names, paths, timestamps, or permissions.
- Reconstruct fragmented files.
- Guarantee complete boundaries for formats without reliable end markers.
- Reliably tell apart formats that share a container signature.
- Validate all internal checksums, tables, codecs, or document structures.
- Provide tested filesystem-aware recovery for NTFS, FAT32, exFAT, APFS, HFS+, or ext4.
- Guarantee that a disk-image file and destination are on different physical disks; that check compares volumes. Windows raw-volume scans do compare physical disk extents and reject a destination sharing the source disk.
- Guarantee a carved candidate is complete enough to preview or play.

Previews support selected image, PDF, Office-text, RTF, plain-text, and media formats. Office content is shown as extracted text, not with its original layout. Preview libraries and media decoders process untrusted files inside the application; they are not isolated in a sandbox. Audio playback also depends on an available system audio device and runtime.

## Why file extensions are not a support guarantee

The signature table contains broad patterns. Some file types have weak or shared markers; container formats can require parsing beyond the initial signature. A matching marker is not a file-integrity check. The app's “signature-bounded” label means only that a simple boundary marker was found.

## Safer recovery practice

Stop writing to the affected device. If possible, create a read-only image using trusted tools and work on a copy. Save candidates to a separate physical device. If the data is valuable or the device is failing, stop and consult a professional; repeated scans can stress failing hardware.
