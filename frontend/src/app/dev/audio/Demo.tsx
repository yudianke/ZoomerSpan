"use client";

import { MiniPlayer, useAudio } from "@/components/audio";

// Playground for the MiniPlayer + narration ducking. Narration uses a public sample mp3.
const NARRATION = "https://interactive-examples.mdn.mozilla.net/media/cc0-audio/t-rex-roar.mp3";
export const SAMPLE_MP3 = "https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3";

export default function Demo() {
  const { speak, stop, playing } = useAudio();
  return (
    <main className="mx-auto max-w-2xl p-6">
      <h1 className="text-2xl font-bold text-navy">MiniPlayer playground</h1>
      <p className="mt-2 text-muted">
        Open the capsule at the bottom left, load a Spotify, YouTube or mp3 link, then try the narration button: it ducks the background audio.
      </p>
      <p className="mt-2 break-all text-sm text-muted">Sample mp3: {SAMPLE_MP3}</p>
      <div className="mt-4 flex gap-2">
        <button onClick={() => speak(NARRATION)} className="rounded-full bg-brand px-4 py-2 font-semibold text-white">
          Play narration clip
        </button>
        <button onClick={stop} className="rounded-full border border-line px-4 py-2 font-semibold">
          Stop
        </button>
      </div>
      <p className="mt-2 text-sm" data-testid="narration-state">{playing ? "Narrating..." : "Idle"}</p>
      <MiniPlayer />
    </main>
  );
}
