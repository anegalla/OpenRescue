# Beginner's guide

## Before using OpenRescue

If files have disappeared, stop using that drive right away. Installing software, downloading files, or saving anything to it can overwrite data that might otherwise be recoverable.

OpenRescue is an early alpha and may not recover usable files. If the files are irreplaceable, consider professional recovery before experimenting.

## Choose the right scan

### Recover deleted files from a disk image

This mode scans bytes in a disk-image file for possible deleted-file content. It does not open a live physical disk. The destination must be on a different detected volume; separate partitions on one physical disk may still be unsafe.

### Find files that still exist

This mode searches filenames and sizes by extension in a chosen folder/drive, or across detected local drives. It does not open file contents, copy files, or find deleted files. Searching every drive can take a long time and will skip folders the current user cannot access.

## Run from source

Follow the platform-specific instructions in the main [README](../README.md). Select the scan mode that matches your goal. Do not select an ordinary photo/document as a disk image. For deleted-file recovery, choose a destination on a separate physical device whenever possible.

## Understand the result

The existing-file mode lists paths that are still present. The disk-image mode outputs candidate byte sequences, not guaranteed recovered originals. Names are generated, original file names and dates are not reconstructed, and the marker check does not prove a candidate will open. Do not run recovered executables or scripts.

If a scan errors, preserve the message and report it with OS and Python version. Redact personal paths and never send the source image or recovered file publicly.
