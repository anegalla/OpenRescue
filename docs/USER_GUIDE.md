# Beginner's guide

## Before using OpenRescue

If files have disappeared, stop using that drive right away. Installing software, downloading files, or saving anything to it can overwrite data that might otherwise be recoverable.

OpenRescue is an early alpha and may not recover usable files. If the files are irreplaceable, consider professional recovery before experimenting.

## Choose the right scan

### Recover deleted files from a disk image or Windows drive

Choose either a disk-image file or a mounted Windows drive letter in the recovery-source window. The image option opens a file picker; the drive option scans the selected volume directly and is available on Windows only. Direct drive access usually requires running OpenRescue as administrator. The source is opened read-only; the scan does not write candidate files. Unmounted disks/partitions and filesystem metadata recovery are not supported.

When the scan finishes, browse results 100 at a time in the file-list view. Select a row to inspect its source and byte offset in the details pane. Filter by name or source, select individual candidates, or select all results matching the current filter. Choose **Save selected files** after reviewing candidates, then choose an output folder on a different physical drive. Turn on **Show recovered (saved) files only** to view files already saved; turn it off to see all candidates. Windows drive scans reject destinations on the same physical disk; disk-image scans reject destinations on the same volume. OpenRescue rereads each selected byte range and checks its hash before saving it. Candidate files may be partial or invalid, and their original names/folders cannot be reconstructed.

After saving, the completion message shows the output folder. Files are organized into subfolders by type and use generated names such as `recovered_00001.jpg`. Select a saved result and choose **Open file location** to open its containing folder. The folder picker is for the output destination, not the recovery source.

### Find files that still exist

This mode searches filenames and sizes by extension in a chosen folder/drive, or across detected local drives. Browse the complete paginated results and filter by name or path. Select a row to see its current location and metadata, then choose **Preview** to open supported content in the separate Preview window. The scan itself does not open or copy file contents, and it does not find deleted files. Searching every drive can take a long time and will skip folders the current user cannot access.

Result paths and candidate metadata are kept in a local temporary database while OpenRescue is running; file contents are not stored there. The database is removed when the app closes normally. A crash or forced shutdown may leave temporary metadata behind.

## Preview a result

Select a result and choose **Preview** in the details pane to inspect supported images, PDF pages, Office/text content, or play detected audio/video in the app. Existing-file results show the current file path. Carved candidates show the source image/drive and byte offset; the original deleted name and folder cannot be recovered by signature carving. Office previews extract text rather than reproducing document layout. A partial candidate may not preview or play.

Previews do not intentionally modify source files. Parsers and media decoders process untrusted data inside the app and are not sandboxed. Do not execute recovered files. Audio playback requires a working output device.

## Run from source

Follow the platform-specific instructions in the main [README](../README.md). Select the scan mode that matches your goal. Do not select an ordinary photo/document as a disk image. For deleted-file recovery, choose a destination on a separate physical device whenever possible.

## Understand the result

The existing-file mode lists paths that are still present. The disk-image mode shows candidate byte sequences for you to select; it does not guarantee original files. Names are generated, original file names and dates are not reconstructed, and the marker check does not prove a candidate will open. Do not run recovered executables or scripts.

If a scan errors, preserve the message and report it with OS and Python version. Redact personal paths and never send the source image or recovered file publicly.
