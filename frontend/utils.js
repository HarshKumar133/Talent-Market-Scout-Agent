import {
  Workflow,
  Search,
  FlaskConical,
  Play,
  ArrowRight,
  CirclePlay,
  ArrowUpRight,
  MessagesSquare,
  GitFork,
  ChevronDown,
  ChevronRight,
  ChevronLeft,
  History,
  FileText,
  ChartNoAxesColumn,
  Brain,
  Settings2,
  Scan,
  Minus,
  Plus,
  Check,
  Database,
  GitBranch,
  Layers,
  MessageCircleQuestion,
  ClipboardList,
  FileCheck2,
  RotateCw,
  PanelRight,
  SlidersHorizontal,
  Download,
  Copy,
  X,
  TextCursorInput,
  SquareStack,
  Activity,
  Braces,
  Clock3,
  BookOpen,
  FileSearch,
  Network,
  Globe,
  MapPin,
} from "lucide";
const icons = {
  Workflow,
  Search,
  FlaskConical,
  Play,
  ArrowRight,
  CirclePlay,
  ArrowUpRight,
  MessagesSquare,
  GitFork,
  ChevronDown,
  ChevronRight,
  ChevronLeft,
  History,
  FileText,
  ChartNoAxesColumn,
  Brain,
  Settings2,
  Scan,
  Minus,
  Plus,
  Check,
  Database,
  GitBranch,
  Layers,
  MessageCircleQuestion,
  ClipboardList,
  FileCheck2,
  RotateCw,
  PanelRight,
  SlidersHorizontal,
  Download,
  Copy,
  X,
  TextCursorInput,
  SquareStack,
  Activity,
  Braces,
  Clock3,
  BookOpen,
  FileSearch,
  Network,
  Globe,
  MapPin,
};
export const $ = (s) => document.querySelector(s);
export const all = (s) => [...document.querySelectorAll(s)];
export const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
export const icon = (name) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true" class="icon">${icons[name]
    .map(
      ([tag, attrs]) =>
        `<${tag} ${Object.entries(attrs)
          .map(([k, v]) => `${k}="${v}"`)
          .join(" ")}/>`,
    )
    .join("")}</svg>`;
export const money = (m, k, div = 1) =>
  m?.percentiles[k]
    ? m.currency +
      " " +
      Math.round(m.percentiles[k] / div).toLocaleString("en-US")
    : "Unavailable";
export async function api(path, data, method = "POST") {
  const r = await fetch(
    "/api/" + path,
    data
      ? {
          method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  const body = await r.json();
  if (!r.ok)
    throw Error(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.[0]?.msg || "Request failed.",
    );
  return body;
}
