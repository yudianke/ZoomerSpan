export default function Choice({ label, options, value, onChange, display }: { label: string; options: string[]; value: string; onChange: (v: string) => void; display?: (v: string) => string }) {
  return (
    <fieldset className="mt-4">
      <legend className="font-bold">{label}</legend>
      <div className="mt-2 flex flex-wrap gap-2">
        {options.map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={value === option}
            onClick={() => onChange(option)}
            className={`rounded-full border px-4 py-1.5 font-bold capitalize ${value === option ? "border-ink bg-ink text-white" : "border-line bg-white hover:bg-soft"}`}
          >
            {display ? display(option) : option}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

export const GENRES = ["fantasy", "sci-fi", "mystery", "adventure"];
export const LEVELS = ["beginner", "intermediate", "advanced"];
