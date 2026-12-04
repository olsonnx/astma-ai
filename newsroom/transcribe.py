"""Run Faster Whisper in a child process so its model leaves memory on exit."""

import argparse
import json
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio")
    parser.add_argument("model_dir")
    parser.add_argument("device", choices=("cpu", "cuda"))
    args = parser.parse_args()

    from faster_whisper import WhisperModel

    model = WhisperModel(
        args.model_dir,
        device=args.device,
        compute_type="int8" if args.device == "cpu" else "int8_float16",
        cpu_threads=4,
        local_files_only=True,
    )
    segments, _ = model.transcribe(
        args.audio,
        language="pl",
        task="transcribe",
        vad_filter=True,
        condition_on_previous_text=False,
        beam_size=3,
    )
    transcript = []
    for segment in segments:
        if segment.text.strip():
            transcript.append(
                {
                    "id": len(transcript) + 1,
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text.strip(),
                }
            )
    # The parent decodes stdout explicitly as UTF-8 on Windows.
    sys.stdout.buffer.write(json.dumps(transcript, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
