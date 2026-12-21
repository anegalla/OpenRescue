def run_scan(self, file_type):
    # Ask user to select a drive image file or raw drive
    drive_path = filedialog.askopenfilename(
        title="Select drive to scan (or drive image file)",
        filetypes=[("All files", "*.*")]
    )
    
    if not drive_path:
        self.scanning = False
        self.go_home()
        return
    
    self.status_label.configure(text="Starting deep scan...")
    
    try:
        with open(drive_path, 'rb') as drive:
            # Get drive size for progress bar
            drive.seek(0, 2)  # Seek to end
            total_size = drive.tell()
            drive.seek(0)  # Seek back to start
            
            chunk_size = 10 * 1024 * 1024  # 10MB chunks
            overlap = 1024 * 1024  # 1MB overlap
            buffer = b''
            bytes_read = 0
            files_found = 0
            
            while self.scanning:
                chunk = drive.read(chunk_size)
                if not chunk:
                    break
                
                buffer += chunk
                bytes_read += len(chunk)
                
                # Update progress
                progress = bytes_read / total_size
                self.progress_bar.set(progress)
                self.status_label.configure(text=f"Scanning... {int(progress * 100)}%")
                
                # Search for file signatures
                for ext, (header, footer, max_size_mb) in SIGNATURES.items():
                    start_idx = 0
                    while True:
                        start_idx = buffer.find(header, start_idx)
                        if start_idx == -1:
                            break
                        
                        if footer:
                            end_idx = buffer.find(footer, start_idx + len(header))
                            if end_idx != -1:
                                end_idx += len(footer)
                                file_data = buffer[start_idx:end_idx]
                                
                                # Save recovered file
                                files_found += 1
                                filename = f"recovered_{files_found:05d}.{ext}"
                                save_path = os.path.join(self.output_folder, ext, filename)
                                
                                with open(save_path, 'wb') as out_file:
                                    out_file.write(file_data)
                                
                                self.recovered_files.append(save_path)
                                
                                # Update UI
                                self.feed_label.configure(text=f"Found: {filename} ({len(file_data)/1024:.1f} KB)")
                                
                                start_idx = end_idx
                        else:
                            start_idx += len(header)
                
                # Keep overlap for next chunk
                buffer = buffer[-overlap:]
        
        if self.scanning:
            self.scan_complete(files_found)
    
    except PermissionError:
        messagebox.showerror(
            "Permission Denied",
            "You need administrator/root privileges to read raw drives.\n\n"
            "On Windows: Run the app as Administrator\n"
            "On Mac/Linux: Run with sudo"
        )
        self.scanning = False
        self.go_home()
    except Exception as e:
        messagebox.showerror("Error", f"An error occurred: {str(e)}")
        self.scanning = False
        self.go_home()