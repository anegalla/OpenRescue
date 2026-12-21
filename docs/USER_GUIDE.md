# Beginner's guide

## Before using OpenRescue

If files have disappeared, stop using that drive right away. Installing software, downloading files, or saving anything to it can overwrite data that might otherwise be recoverable.

OpenRescue is an early alpha and may not recover usable files. If the files are irreplaceable, consider professional recovery before experimenting.

## What the current app scans

The app currently asks for a file or disk-image file. It does **not** list or discover physical drives. Selecting an ordinary document or photo is not the same as selecting a disk image; useful scans require a source containing raw disk/image data.

## Run from source

Follow the platform-specific instructions in the main [README](../README.md). Select a source file, then choose a destination. Choose a destination on a separate physical device whenever possible. The app can only compare detected volumes, not confirm that two volumes are different physical disks.

## Understand the result

The result list contains candidate byte sequences, not guaranteed recovered originals. Names are generated, original file names and dates are not reconstructed, and the marker check does not prove a candidate will open. Do not run recovered executables or scripts.

If a scan errors, preserve the message and report it with OS and Python version. Redact personal paths and never send the source image or recovered file publicly.
