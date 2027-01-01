const PATHS = {
  plus: "M12 5v14M5 12h14",
  today: "M4 6h16M4 10h10M4 14h16M4 18h10",
  voice: "M4 10v4M8 7v10M12 4v16M16 8v8M20 10v4",
  pen: "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3",
  activity: "M3 12h4l3-7 4 14 3-7h4",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5",
  check: "M5 12.5l4.5 4.5L19 7.5",
  cross: "M6 6l12 12M18 6L6 18",
  question: "M8.5 9a3.5 3.5 0 1 1 5 3.2c-1 .5-1.5 1-1.5 2.3M12 18.5v.1",
  minus: "M6 12h12",
  left: "M14 6l-6 6 6 6",
  right: "M10 6l6 6-6 6",
  undo: "M8 5L4 9l4 4M4 9h10a5 5 0 0 1 0 10h-3",
  redo: "M16 5l4 4-4 4M20 9H10a5 5 0 0 0 0 10h3",
  bin: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  busy: "M12 3a9 9 0 1 0 9 9",
};

export function Icon({ name, size = 18 }: { name: keyof typeof PATHS; size?: number }) {
  const bold = ["plus", "check", "cross", "question", "minus", "busy"].includes(name);
  return (
    <svg
      aria-hidden="true" className={name === "busy" ? "busy" : undefined} width={size} height={size}
      viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={bold ? 2.2 : 1.7}
      strokeLinecap="round" strokeLinejoin="round"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
