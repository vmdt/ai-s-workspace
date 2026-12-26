const lines = [
  "M290 300L130 170",
  "M290 300L450 150",
  "M290 300L110 430",
  "M290 300L470 440",
  "M290 300L300 540",
  "M130 170L60 80",
  "M450 150L540 60",
  "M470 440L550 340",
  "M110 430L190 560",
];

const nodes = [
  { x: 290, y: 300, r: 44, fill: "#FFE27A" },
  { x: 130, y: 170, r: 24, fill: "#9ED6C6" },
  { x: 450, y: 150, r: 28, fill: "#9ED6C6" },
  { x: 110, y: 430, r: 22, fill: "#9ED6C6" },
  { x: 470, y: 440, r: 30, fill: "#9ED6C6" },
  { x: 300, y: 540, r: 18, fill: "#5FA897" },
  { x: 60, y: 80, r: 12, fill: "#5FA897" },
  { x: 540, y: 60, r: 14, fill: "#5FA897" },
  { x: 550, y: 340, r: 14, fill: "#5FA897" },
  { x: 190, y: 560, r: 12, fill: "#5FA897" },
];

export function Illustration() {
  return (
    <svg viewBox="0 0 600 620" className="w-full max-w-[560px]" aria-hidden>
      <g stroke="#5FA897" strokeWidth="3">
        {lines.map((d) => (
          <path key={d} d={d} />
        ))}
      </g>
      {nodes.map(({ x, y, r, fill }) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill={fill} />
      ))}
    </svg>
  );
}
