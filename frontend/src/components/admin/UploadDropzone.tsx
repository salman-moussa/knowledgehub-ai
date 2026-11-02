import { type DragEvent, useId, useState } from "react";

interface UploadDropzoneProps {
  onFiles: (files: File[]) => void;
  disabled?: boolean;
  maxMb: number;
}

const ACCEPT = ".pdf,.docx,.txt,.csv";

/**
 * Drop a file or choose one (provided, Session 9). It only hands the files to onFiles: the backend checks
 * size, type and name, so a renamed file is still rejected there.
 */
export function UploadDropzone({ onFiles, disabled = false, maxMb }: UploadDropzoneProps) {
  const inputId = useId();
  const [over, setOver] = useState(false);

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setOver(false);
    if (!disabled && event.dataTransfer.files.length > 0) onFiles(Array.from(event.dataTransfer.files));
  }

  return (
    <label
      htmlFor={inputId}
      onDragOver={(event) => {
        event.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={handleDrop}
      data-over={over || undefined}
      aria-disabled={disabled || undefined}
      className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-slate-300 bg-white px-4 py-6 text-center hover:border-slate-400 focus-within:ring-2 focus-within:ring-slate-300 data-[over]:border-slate-900 data-[over]:bg-slate-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-60"
    >
      <span className="text-sm font-medium text-slate-900">Drop a file here or choose a file</span>
      <span className="mt-1 text-xs text-slate-500">PDF, DOCX, TXT or CSV, at most {maxMb} MB</span>
      <input
        id={inputId}
        type="file"
        accept={ACCEPT}
        disabled={disabled}
        className="sr-only"
        onChange={(event) => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = ""; // choosing the same file again fires onChange again
          if (files.length > 0) onFiles(files);
        }}
      />
    </label>
  );
}
