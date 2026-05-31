import { useEffect, useRef, useState } from "react";

// Real, publicly-reported Jordanian organ-donation stories. Hard-coded per the
// demo spec — these are not fetched from the API.
const HERO_STORIES = [
  {
    id: 1,
    type: "DONOR FAMILY",
    name: "The Tameh Family",
    year: "2014",
    hospital: "King Hussein Medical City, Amman",
    quote:
      "When 18-year-old Maysoon was pronounced brain-dead after a road accident, her family made a decision that would give three other Jordanians a second chance at life. Her corneas restored sight to Sarah Hassan, a 15-year-old girl who had lost hope of ever seeing clearly again.",
    image:
      "https://images.unsplash.com/photo-1576091160550-2173dba999ef?w=800&q=80",
    badge_color: "#10b981",
  },
  {
    id: 2,
    type: "RECIPIENT",
    name: "Eyad Khaled",
    year: "2020",
    hospital: "Jordan University Hospital, Amman",
    quote:
      "Born with three non-functioning kidneys and facing a childhood of hospitals and surgeries, Eyad's mother donated her kidney when he was 16. 'I could finally live my life normally — something I never thought would be possible,' Eyad told the Jordan Times.",
    image:
      "https://images.unsplash.com/photo-1559757148-5c350d0d3c56?w=800&q=80",
    badge_color: "#3b82f6",
  },
  {
    id: 3,
    type: "LIVING DONOR",
    name: "Umm Eyad",
    year: "2020",
    hospital: "Jordan University Hospital, Amman",
    quote:
      "After donating her kidney to her son, Umm Eyad registered for full post-death organ donation. 'Through organ donation, I found purpose in giving life. My organs could give hope to five more patients after I am gone.'",
    image:
      "https://images.unsplash.com/photo-1584820927498-cfe5211fd8bf?w=800&q=80",
    badge_color: "#f59e0b",
  },
  {
    id: 4,
    type: "PIONEER DONOR",
    name: "The Hijazeen Family",
    year: "1986",
    hospital: "Jordan",
    quote:
      "Jordanian comedian Musa Hijazeen became one of the first public figures to speak about organ donation after his family donated his brother's organs in 1986 — helping to change public perception in Jordan one story at a time.",
    image:
      "https://images.unsplash.com/photo-1527613426441-4da17471b66d?w=800&q=80",
    badge_color: "#8b5cf6",
  },
  {
    id: 5,
    type: "DONOR FAMILY",
    name: "Anonymous Jordanian Family",
    year: "2018",
    hospital: "Amman",
    quote:
      "A family donated their daughter's organs after she passed away from brain damage. Her heart, liver, and kidney saved and improved the lives of four Jordanian citizens. HRH Prince Raad personally visited the family to thank them for their extraordinary generosity.",
    image:
      "https://images.unsplash.com/photo-1612349317150-e413f6a5b16d?w=800&q=80",
    badge_color: "#ef4444",
  },
];

const INTERVAL_MS = 6000;

export function HeroCarousel() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const timer = useRef(null);

  const count = HERO_STORIES.length;
  const go = (i) => setIndex(((i % count) + count) % count);
  const next = () => go(index + 1);
  const prev = () => go(index - 1);

  useEffect(() => {
    if (paused) return undefined;
    timer.current = setInterval(() => {
      setIndex((i) => (i + 1) % count);
    }, INTERVAL_MS);
    return () => clearInterval(timer.current);
  }, [paused, count]);

  const active = HERO_STORIES[index];

  return (
    <div
      className="relative w-full max-w-lg rounded-2xl border border-border overflow-hidden bg-surface shadow-xl"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      role="region"
      aria-label="Jordanian organ donation stories"
    >
      <div className="relative h-[15.5rem]">
        {HERO_STORIES.map((s, i) => (
          <article
            key={s.id}
            aria-hidden={i !== index}
            className={`absolute inset-0 transition-opacity duration-700 ${
              i === index ? "opacity-100" : "opacity-0 pointer-events-none"
            }`}
          >
            <div
              className="absolute inset-0 bg-cover bg-center scale-105"
              style={{ backgroundImage: `url(${s.image})`, filter: "blur(2px)" }}
            />
            <div
              className="absolute inset-0"
              style={{
                background:
                  "linear-gradient(180deg, color-mix(in oklch, var(--color-bg) 35%, transparent) 0%, color-mix(in oklch, var(--color-bg) 78%, transparent) 55%, var(--color-bg) 100%)",
              }}
            />
            <div className="relative h-full flex flex-col justify-end p-5">
              <span
                className="self-start rounded-full px-2.5 py-1 text-[0.6rem] font-bold uppercase tracking-widest text-white shadow"
                style={{ backgroundColor: s.badge_color }}
              >
                {s.type}
              </span>
              <p className="mt-3 text-[0.82rem] leading-snug text-text line-clamp-4">
                “{s.quote}”
              </p>
              <p className="mt-2 text-xs font-semibold text-text">
                {s.name}{" "}
                <span className="text-muted font-normal">
                  · {s.hospital} · {s.year}
                </span>
              </p>
            </div>
          </article>
        ))}

        <button
          type="button"
          onClick={prev}
          aria-label="Previous story"
          className="absolute left-2 top-1/2 -translate-y-1/2 z-10 inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-bg/70 text-text backdrop-blur hover:bg-elevated transition"
        >
          ‹
        </button>
        <button
          type="button"
          onClick={next}
          aria-label="Next story"
          className="absolute right-2 top-1/2 -translate-y-1/2 z-10 inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-bg/70 text-text backdrop-blur hover:bg-elevated transition"
        >
          ›
        </button>
      </div>

      <div className="flex items-center justify-center gap-2 py-3 bg-surface">
        {HERO_STORIES.map((s, i) => (
          <button
            key={s.id}
            type="button"
            onClick={() => go(i)}
            aria-label={`Go to story ${i + 1}`}
            className={`h-1.5 rounded-full transition-all ${
              i === index
                ? "w-6 bg-[var(--color-primary)]"
                : "w-1.5 bg-border hover:bg-elevated"
            }`}
          />
        ))}
      </div>
    </div>
  );
}

export default HeroCarousel;
