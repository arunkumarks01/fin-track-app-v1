import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "FinTrack v2",
    short_name: "FinTrack",
    description: "Learning-first NSE research and paper-trading platform",
    start_url: "/",
    display: "standalone",
    orientation: "portrait-primary",
    background_color: "#0a0a0a",
    theme_color: "#0a0a0a",
    categories: ["finance"],
    icons: [
      {
        src: "/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "any",
      },
      {
        src: "/icon.svg",
        sizes: "any",
        type: "image/svg+xml",
        purpose: "maskable",
      },
    ],
    shortcuts: [
      {
        name: "Candidates",
        short_name: "Scan",
        url: "/candidates",
        description: "Evaluate candidate setups",
      },
      {
        name: "Paper trading",
        short_name: "Paper",
        url: "/paper",
        description: "Paper trading workspace",
      },
      {
        name: "Learn",
        short_name: "Learn",
        url: "/learn",
        description: "Glossary and strategy guides",
      },
    ],
  };
}
