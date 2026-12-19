import { ChevronDown, FileJson, FileText, Subtitles } from "lucide-react";
import { exportUrl } from "../../api/client";
import { useT } from "../../i18n";
import { useEditor } from "../../stores/editorStore";
import { Popover } from "../ui/Popover";
import { toast } from "../ui/Toasts";

const FORMATS = [
  { fmt: "txt", label: "TXT", hint: "Plain text", icon: FileText },
  { fmt: "srt", label: "SRT", hint: "Subtitles", icon: Subtitles },
  { fmt: "vtt", label: "VTT", hint: "Web subtitles", icon: Subtitles },
  { fmt: "json", label: "JSON", hint: "Words + timings", icon: FileJson },
];

export function ExportMenu({ tid }: { tid: number }) {
  const t = useT();
  const download = async (fmt: string) => {
    await useEditor.getState().flush(); // export the latest edits
    const a = document.createElement("a");
    a.href = exportUrl(tid, fmt);
    a.download = "";
    document.body.appendChild(a);
    a.click();
    a.remove();
    toast.success(`${t("common.exported")} (${fmt.toUpperCase()})`);
  };
  return (
    <Popover
      label={t("tr.export")}
      trigger={() => (
        <button className="btn">
          {t("tr.export")} <ChevronDown size={15} />
        </button>
      )}
    >
      {(close) =>
        FORMATS.map(({ fmt, label, hint, icon: Icon }) => (
          <button
            key={fmt}
            className="menu-item"
            onClick={() => {
              close();
              void download(fmt);
            }}
          >
            <Icon size={15} />
            <span className="font-medium">{label}</span>
            <span className="ml-auto text-xs text-muted">{hint}</span>
          </button>
        ))
      }
    </Popover>
  );
}
