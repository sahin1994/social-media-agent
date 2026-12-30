export type Theme = "auto" | "light" | "night";

export const theme = (): Theme => (localStorage.getItem("theme") as Theme | null) ?? "auto";

export function showTheme(chosen: Theme = theme()): void {
  localStorage.setItem("theme", chosen);
  document.documentElement.dataset.theme = chosen;
}
