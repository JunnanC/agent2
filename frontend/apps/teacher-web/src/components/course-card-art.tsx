const illustrations = ["book", "terminal", "network", "flask"] as const;

/** A stable pseudo-random assignment shared across browsers and page reloads. */
export function CourseCardArt({ courseId }: { courseId: string }) {
  let hash = 2166136261;
  for (const character of courseId) hash = Math.imul(hash ^ character.charCodeAt(0), 16777619);
  const variant = illustrations[(hash >>> 0) % illustrations.length];
  return <svg className="teacher-course-art" data-illustration={variant} viewBox="0 0 240 160"
    fill="none" aria-hidden="true" focusable="false">
    <circle cx="160" cy="91" r="62" className="course-art-disc" />
    <g stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      {variant === "book" && <>
        <path d="M76 48c24-9 45-8 62 4 17-12 38-13 62-4v78c-24-8-45-6-62 5-17-11-38-13-62-5Z" />
        <path d="M138 53v77M88 68c14-3 25-1 36 4m-36 13c14-3 25-1 36 4m-36 13c14-3 25-1 36 4m28-34c11-5 22-7 36-4m-36 21c11-5 22-7 36-4m-36 21c11-5 22-7 36-4" />
        <path d="m45 118 12-12 12 12-12 12ZM204 25v16m-8-8h16" />
      </>}
      {variant === "terminal" && <>
        <rect x="65" y="39" width="140" height="94" rx="9" />
        <path d="M65 60h140m-117 18 15 13-15 13m30 0h24m-35 43h56m-44-14-4 14m35-14 4 14" />
        <circle cx="78" cy="49" r="1" /><circle cx="87" cy="49" r="1" /><circle cx="96" cy="49" r="1" />
        <path d="m169 80-9 22m21-20 9 9-9 9M42 73v16m-8-8h16" />
      </>}
      {variant === "network" && <>
        <path d="m132 47-42 50m55-48 42 49m-83 7h70m-74 10 26 24m54-25-28 24" />
        <circle cx="138" cy="35" r="18" /><circle cx="86" cy="108" r="19" />
        <circle cx="191" cy="108" r="19" /><circle cx="139" cy="147" r="12" />
        <path d="M130 35h16m-8-8v16M78 108h16m89-4h16m-16 8h16M51 34v14m-7-7h14" />
      </>}
      {variant === "flask" && <>
        <path d="M107 30h42m-35 0v43l-36 56a10 10 0 0 0 9 15h83a10 10 0 0 0 9-15l-37-56V30M95 106h66" />
        <circle cx="117" cy="121" r="4" /><circle cx="143" cy="130" r="3" />
        <circle cx="128" cy="92" r="4" /><circle cx="132" cy="56" r="3" />
        <path d="M182 41h20m-15 0v42a10 10 0 0 0 20 0V41m-20 25h20M51 87v16m-8-8h16" />
      </>}
    </g>
    <path d="M26 147h188" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
  </svg>;
}
