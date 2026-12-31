"""
Subtitle Processor Module for ClipForge.
Handles SRT encoding normalization, intelligent line wrapping (protecting words & URLs),
custom styling, position alignment, and FFmpeg subtitles filter syntax generation.
"""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import re
from typing import Dict, Optional
import uuid

from app.utils.path_utils import escape_ffmpeg_filter_path, ensure_dir


class SubtitlePosition(str, Enum):
    BOTTOM = "bottom"    # 底部居中 (Alignment=2)
    CENTER = "center"    # 画面正中 (Alignment=5)
    TOP = "top"          # 顶部居中 (Alignment=6)


@dataclass(frozen=True)
class SubtitleStylePreset:
    key: str
    label: str
    primary_color: str       # ASS &HAABBGGRR
    outline_color: str       # ASS &HAABBGGRR
    outline_width: int
    shadow: int
    bold: bool
    preview_fg: str          # Qt hex #RRGGBB
    preview_outline: str     # Qt hex #RRGGBB
    description: str = ""


SUBTITLE_STYLE_PRESETS: Dict[str, SubtitleStylePreset] = {
    "black_white_flat": SubtitleStylePreset(
        key="black_white_flat",
        label="黑字粗白边 (剪映扁平)",
        primary_color="&H00000000",
        outline_color="&H00FFFFFF",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#000000",
        preview_outline="#FFFFFF",
        description="纯黑粗体 + 粗白外描边 + 零阴影，贴合画面不悬浮",
    ),
    "white_black_flat": SubtitleStylePreset(
        key="white_black_flat",
        label="白字黑边 (扁平无影)",
        primary_color="&H00FFFFFF",
        outline_color="&H00000000",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFFFFF",
        preview_outline="#000000",
        description="纯白粗体 + 黑色描边 + 零阴影，清爽贴合",
    ),
    "yellow_black_flat": SubtitleStylePreset(
        key="yellow_black_flat",
        label="黄字黑边 (醒目扁平)",
        primary_color="&H0000E5FF",
        outline_color="&H00000000",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFE500",
        preview_outline="#000000",
        description="明黄粗体 + 黑色描边 + 零阴影，高对比度",
    ),
    "white_blue_flat": SubtitleStylePreset(
        key="white_blue_flat",
        label="白字蓝边 (清爽解说)",
        primary_color="&H00FFFFFF",
        outline_color="&H00D84E1D",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFFFFF",
        preview_outline="#1D4ED8",
        description="白字深蓝粗描边 + 零阴影，清爽干净",
    ),
    "white_red_flat": SubtitleStylePreset(
        key="white_red_flat",
        label="白字红边 (热血爆款)",
        primary_color="&H00FFFFFF",
        outline_color="&H002626DC",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFFFFF",
        preview_outline="#DC2626",
        description="白字正红粗描边 + 零阴影，强视觉冲击",
    ),
    "white_pink_flat": SubtitleStylePreset(
        key="white_pink_flat",
        label="白字粉边 (甜宠言情)",
        primary_color="&H00FFFFFF",
        outline_color="&H009948EC",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFFFFF",
        preview_outline="#EC4899",
        description="白字玫粉描边 + 零阴影，适合甜宠/现代言情",
    ),
    "white_purple_flat": SubtitleStylePreset(
        key="white_purple_flat",
        label="白字紫边 (玄幻修仙)",
        primary_color="&H00FFFFFF",
        outline_color="&H00ED3A7C",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FFFFFF",
        preview_outline="#7C3AED",
        description="白字紫罗兰描边 + 零阴影，适合玄幻/奇幻题材",
    ),
    "gold_brown_flat": SubtitleStylePreset(
        key="gold_brown_flat",
        label="金字棕边 (古风宫斗)",
        primary_color="&H0047E0FD",
        outline_color="&H000F3578",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#FDE047",
        preview_outline="#78350F",
        description="浅金字深棕描边 + 零阴影，古风质感",
    ),
    "cyan_black_flat": SubtitleStylePreset(
        key="cyan_black_flat",
        label="青字黑边 (悬疑科幻)",
        primary_color="&H00EED322",
        outline_color="&H00000000",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#22D3EE",
        preview_outline="#000000",
        description="青蓝字黑描边 + 零阴影，冷色调悬疑感",
    ),
    "orange_white_flat": SubtitleStylePreset(
        key="orange_white_flat",
        label="橙字白边 (活力种草)",
        primary_color="&H001673F9",
        outline_color="&H00FFFFFF",
        outline_width=2,
        shadow=0,
        bold=True,
        preview_fg="#F97316",
        preview_outline="#FFFFFF",
        description="亮橙字粗白描边 + 零阴影，活泼醒目",
    ),
    "white_black_classic": SubtitleStylePreset(
        key="white_black_classic",
        label="白字黑边 (经典微影)",
        primary_color="&H00FFFFFF",
        outline_color="&H00000000",
        outline_width=2,
        shadow=1,
        bold=False,
        preview_fg="#FFFFFF",
        preview_outline="#000000",
        description="传统白字黑边，带轻微阴影立体感",
    ),
}

DEFAULT_STYLE_PRESET_KEY = "black_white_flat"
CUSTOM_STYLE_PRESET_KEY = "custom"


def get_subtitle_style_preset(preset_key: Optional[str]) -> SubtitleStylePreset:
    if preset_key and preset_key in SUBTITLE_STYLE_PRESETS:
        return SUBTITLE_STYLE_PRESETS[preset_key]
    return SUBTITLE_STYLE_PRESETS[DEFAULT_STYLE_PRESET_KEY]


def hex_to_ass_color(hex_color: str, fallback: str = "&H00FFFFFF") -> str:
    """Converts Qt #RRGGBB hex string to ASS &HAABBGGRR color string."""
    s = (hex_color or "").strip().lstrip("#").upper()
    if len(s) != 6 or not re.fullmatch(r"[0-9A-F]{6}", s):
        return fallback
    rr, gg, bb = s[0:2], s[2:4], s[4:6]
    return f"&H00{bb}{gg}{rr}"


def ass_color_to_hex(ass_color: str, fallback: str = "#FFFFFF") -> str:
    """Converts ASS &HAABBGGRR color string to Qt #RRGGBB hex string."""
    s = (ass_color or "").strip().upper()
    m = re.match(r"^&H[0-9A-F]{2}([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})$", s)
    if not m:
        return fallback
    bb, gg, rr = m.group(1), m.group(2), m.group(3)
    return f"#{rr}{gg}{bb}"


def infer_preset_key_from_style(
    primary_color: str,
    outline_color: str,
    shadow: int = 0,
    bold: bool = False,
) -> str:
    """Finds the best matching preset key for legacy projects without an explicit preset key."""
    p_norm = (primary_color or "").strip().upper()
    o_norm = (outline_color or "").strip().upper()
    for key, preset in SUBTITLE_STYLE_PRESETS.items():
        if (
            preset.primary_color.upper() == p_norm
            and preset.outline_color.upper() == o_norm
            and preset.shadow == int(shadow)
            and preset.bold == bool(bold)
        ):
            return key
    for key, preset in SUBTITLE_STYLE_PRESETS.items():
        if preset.primary_color.upper() == p_norm and preset.outline_color.upper() == o_norm:
            return key
    return "white_black_classic"


class SubtitleConfig:
    def __init__(
        self,
        font_name: str = "Microsoft YaHei",
        font_size: int = 16,
        primary_color: str = "&H00FFFFFF",  # ASS Hex: &HAABBGGRR (White)
        outline_color: str = "&H00000000",  # Black outline
        outline_width: int = 2,
        shadow: int = 1,
        bold: bool = False,
        style_preset: Optional[str] = None,
        position: SubtitlePosition = SubtitlePosition.BOTTOM,
        margin_v: int = 100,  # Vertical margin in pixels
        margin_l: int = 60,   # Left safety margin
        margin_r: int = 60,   # Right safety margin
        max_line_chars: int = 18,  # Max CJK characters per line before wrapping
        fonts_dir: Optional[str | Path] = None
    ):
        self.font_name = font_name
        self.font_size = font_size
        self.primary_color = primary_color
        self.outline_color = outline_color
        self.outline_width = outline_width
        self.shadow = shadow
        self.bold = bool(bold)
        self.style_preset = style_preset
        self.position = position
        self.margin_v = margin_v
        self.margin_l = margin_l
        self.margin_r = margin_r
        self.max_line_chars = max_line_chars
        self.fonts_dir = str(Path(fonts_dir).resolve()) if fonts_dir else None

    @classmethod
    def from_preset(
        cls,
        preset_key: str,
        font_name: str = "Microsoft YaHei",
        font_size: int = 10,
        outline_width: Optional[int] = None,
        shadow: Optional[int] = None,
        bold: Optional[bool] = None,
        position: SubtitlePosition = SubtitlePosition.CENTER,
        margin_v: int = 0,
        margin_l: int = 30,
        margin_r: int = 30,
        max_line_chars: int = 24,
        fonts_dir: Optional[str | Path] = None,
    ) -> "SubtitleConfig":
        preset = get_subtitle_style_preset(preset_key)
        return cls(
            font_name=font_name,
            font_size=font_size,
            primary_color=preset.primary_color,
            outline_color=preset.outline_color,
            outline_width=preset.outline_width if outline_width is None else int(outline_width),
            shadow=preset.shadow if shadow is None else int(shadow),
            bold=preset.bold if bold is None else bool(bold),
            style_preset=preset.key,
            position=position,
            margin_v=margin_v,
            margin_l=margin_l,
            margin_r=margin_r,
            max_line_chars=max_line_chars,
            fonts_dir=fonts_dir,
        )

    def get_alignment_code(self) -> int:
        """
        Returns ASS/SSA alignment number:
        2 = bottom-center
        6 = top-center
        10 = middle-center (exact geometric center in FFmpeg subtitles filter)
        """
        if self.position == SubtitlePosition.CENTER:
            return 10
        elif self.position == SubtitlePosition.TOP:
            return 6
        return 2

    def to_force_style_str(self) -> str:
        """Serializes styling into FFmpeg force_style string."""
        alignment = self.get_alignment_code()
        # When vertically centered, MarginV should be 0 to keep dead center
        margin_v = 0 if self.position == SubtitlePosition.CENTER else self.margin_v
        bold_val = 1 if self.bold else 0
        return (
            f"FontName={self.font_name},"
            f"FontSize={self.font_size},"
            f"Bold={bold_val},"
            f"BorderStyle=1,"
            f"PrimaryColour={self.primary_color},"
            f"OutlineColour={self.outline_color},"
            f"Outline={self.outline_width},"
            f"Shadow={self.shadow},"
            f"Alignment={alignment},"
            f"MarginV={margin_v},"
            f"MarginL={self.margin_l},"
            f"MarginR={self.margin_r},"
            f"WrapStyle=2"
        )


# CJK characters that should NOT start a new line (Hangul/Chinese punctuation rules)
NO_START_PUNCTUATIONS = set("，。？！；：、’”）》}】…~·?!,;:!\"')]>}")


def wrap_subtitle_text(text: str, max_chars: int = 24) -> str:
    """
    Intelligently wraps subtitle lines:
    - Protects URLs and English words from being broken across lines.
    - Favors punctuation break points (，。？！；：, . ! ?).
    - Enforces typography rules: never start a new line with trailing punctuations.
      Trailing punctuation clusters (e.g. ……！！！) always stick to preceding text.
    - Preserves short sentences without unnecessary line breaks (up to max_chars=24).
    """
    text = text.strip()
    if len(text) <= max_chars:
        return text

    # If already contains manual line breaks, process line by line
    if "\n" in text:
        return "\n".join(wrap_subtitle_text(line, max_chars) for line in text.split("\n"))

    # Tokenize into chunks: URLs, English words/numbers, CJK characters, punctuations
    pattern = re.compile(
        r'(https?://\S+|www\.\S+|[a-zA-Z0-9_\-\.]+|[\u4e00-\u9fa5]|[，。？！；：“”‘’（）《》、…~·\s]|\S)'
    )
    tokens = pattern.findall(text)

    lines = []
    current_line = []
    current_len = 0.0

    for token in tokens:
        is_cjk = bool(re.match(r'[\u4e00-\u9fa5]', token))
        t_len = 1.0 if is_cjk else max(0.55 * len(token), 0.5)

        # If adding token exceeds max_chars
        if current_len + t_len > max_chars and current_line:
            # Trailing punctuation attaches to current line regardless of length
            if token in NO_START_PUNCTUATIONS:
                current_line.append(token)
                current_len += t_len
            else:
                lines.append("".join(current_line))
                current_line = [token]
                current_len = t_len
        else:
            current_line.append(token)
            current_len += t_len

    if current_line:
        lines.append("".join(current_line))

    # Second pass: ensure NO line starts with trailing punctuation
    final_lines = []
    for line in lines:
        cleaned_line = line.strip()
        if not cleaned_line:
            continue
        if final_lines and cleaned_line[0] in NO_START_PUNCTUATIONS:
            # Shift leading punctuations to previous line
            punc_idx = 0
            while punc_idx < len(cleaned_line) and cleaned_line[punc_idx] in NO_START_PUNCTUATIONS:
                punc_idx += 1
            leading_puncs = cleaned_line[:punc_idx]
            rest = cleaned_line[punc_idx:].strip()
            final_lines[-1] += leading_puncs
            if rest:
                final_lines.append(rest)
        else:
            final_lines.append(cleaned_line)

    return "\n".join(final_lines)


def normalize_srt_to_utf8(
    srt_path: str | Path,
    temp_dir: str | Path,
    max_line_chars: int = 24
) -> str:
    """
    Reads an SRT file, auto-detects encoding (UTF-8, UTF-8-SIG, GBK, CP936),
    applies smart line wrapping, and saves a clean UTF-8 copy in temp_dir.
    """
    raw_path = Path(srt_path).resolve()
    if not raw_path.is_file():
        raise FileNotFoundError(f"SRT 字幕文件不存在: {raw_path}")

    # Read bytes to inspect encoding
    data = raw_path.read_bytes()
    content = ""
    for enc in ["utf-8-sig", "utf-8", "gb18030", "gbk", "cp936"]:
        try:
            content = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    if not content:
        raise ValueError(f"无法识别 SRT 字幕编码格式: {raw_path}")

    # Process subtitle blocks
    # Standard SRT block regex: index \n timestamp --> timestamp \n text \n\n
    blocks = re.split(r'\r?\n\r?\n', content.strip())
    cleaned_blocks = []

    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) >= 3:
            idx = lines[0]
            timestamp = lines[1]
            text = " ".join(lines[2:])
            # Wrap text intelligently
            wrapped_text = wrap_subtitle_text(text, max_chars=max_line_chars)
            cleaned_blocks.append(f"{idx}\n{timestamp}\n{wrapped_text}")
        elif len(lines) == 2 and "-->" in lines[1]:
            cleaned_blocks.append("\n".join(lines))
        elif block.strip():
            cleaned_blocks.append(block.strip())

    cleaned_content = "\n\n".join(cleaned_blocks) + "\n"

    # Ensure UTF-8 clean file with isolated UUID to prevent multi-task write collision
    out_dir = ensure_dir(temp_dir)
    target_path = out_dir / f"clean_{raw_path.stem}_{uuid.uuid4().hex[:8]}.srt"
    target_path.write_text(cleaned_content, encoding="utf-8")
    return str(target_path)


def build_subtitles_filter(
    clean_srt_path: str | Path,
    config: SubtitleConfig,
    fonts_dir: Optional[str | Path] = None
) -> str:
    """
    Generates a properly-escaped subtitles filter for FFmpeg:
    subtitles='<escaped_path>':fontsdir='<escaped_fontsdir>':force_style='<style_str>'
    """
    escaped_path = escape_ffmpeg_filter_path(clean_srt_path)
    style_str = config.to_force_style_str()
    effective_fonts_dir = fonts_dir or config.fonts_dir
    if effective_fonts_dir and Path(effective_fonts_dir).is_dir():
        escaped_fontsdir = escape_ffmpeg_filter_path(effective_fonts_dir)
        return f"subtitles='{escaped_path}':fontsdir='{escaped_fontsdir}':force_style='{style_str}'"
    return f"subtitles='{escaped_path}':force_style='{style_str}'"
