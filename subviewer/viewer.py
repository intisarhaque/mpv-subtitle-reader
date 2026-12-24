"""Subtitle viewer for the mpv subtest.lua script.

Usage: pythonw viewer.py "<path to .subs.log>"

Shows the file, follows it as it grows, redraws when it is rewritten,
highlights the latest subtitle and has Ctrl+F search.
"""

import os
import re
import sys
import tkinter as tk
from tkinter import font as tkfont

# ---- look ----------------------------------------------------------------
BG = "#F4ECD8"             # sepia background
FG = "#111111"             # near-black text
TIMESTAMP_FG = "#383737"   # timestamp column
LATEST_BG = "#E6D3A3"      # latest subtitle
MATCH_BG = "#F3D67A"       # every search match
CURRENT_MATCH_BG = "#E89A3C"  # the match you are on
BUTTON_BG = "#5C4A32"
BUTTON_FG = "#F4ECD8"
TITLE_BAR_BG = "#303030"   # window title bar (exact colour on Windows 11 only)
THUMB = "#B3A78F"          # scrollbar thumb (the part you drag)
THUMB_HOVER = "#7D7262"    # thumb while the mouse is over it or dragging
THUMB_WIDTH = 6            # thumb thickness in pixels
THUMB_WIDTH_HOVER = 10
FONT_FAMILY = "Consolas"
FONT_SIZE = 13
COLUMN_GAP = 18            # pixels between the timestamp column and the text column

POLL_MS = 300              # how often to check the file

# a line from the file that starts a subtitle, e.g. "00:00:10,260 - I believe..."
# group 1 = the timestamp, group 2 = the text (any separator in between is dropped)
CUE_LINE = re.compile(r"^(\d\d:\d\d:\d\d,\d\d\d)(?:\s*[-|]\s*|\s+)?(.*)$")


class ThinScrollbar(tk.Canvas):
    """A Firefox-style scrollbar: no track, no arrows, just a rounded thumb.

    Works like a normal scrollbar: the Text widget calls set(first, last),
    and this calls command("moveto", ...) or command("scroll", ...).
    """

    PAD = 4         # space above and below the thumb
    MIN_LENGTH = 30  # shortest the thumb gets, so it's always easy to grab

    def __init__(self, parent, command):
        super().__init__(parent, width=THUMB_WIDTH_HOVER + 6, bg=BG,
                         highlightthickness=0, bd=0)
        self.command = command
        self.first, self.last = 0.0, 1.0
        self.hover = False
        self.drag_start = None   # (mouse y, first) when a drag began

        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self.set_hover(True))
        self.bind("<Leave>", lambda e: self.set_hover(False))
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<ButtonRelease-1>", self.on_release)
        self.bind("<MouseWheel>", self.on_wheel)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def set_hover(self, value):
        self.hover = value
        self.redraw()

    def usable_height(self):
        return max(self.winfo_height() - 2 * self.PAD, 1)

    def thumb_span(self):
        """Top and bottom of the thumb, in pixels."""
        usable = self.usable_height()
        top = self.PAD + self.first * usable
        bottom = self.PAD + self.last * usable
        if bottom - top < self.MIN_LENGTH:
            middle = (top + bottom) / 2
            top = max(self.PAD, middle - self.MIN_LENGTH / 2)
            bottom = min(self.PAD + usable, top + self.MIN_LENGTH)
        return top, bottom

    def redraw(self):
        self.delete("all")
        if self.first <= 0.0 and self.last >= 1.0:
            return   # everything fits: no thumb, like Firefox
        active = self.hover or self.drag_start is not None
        width = THUMB_WIDTH_HOVER if active else THUMB_WIDTH
        colour = THUMB_HOVER if active else THUMB
        x = self.winfo_width() / 2
        top, bottom = self.thumb_span()
        # a thick line with round ends; the ends stick out by width/2,
        # so start and finish that much further in
        y1 = top + width / 2
        y2 = max(y1, bottom - width / 2)
        self.create_line(x, y1, x, y2, width=width, fill=colour, capstyle="round")

    def on_press(self, event):
        top, bottom = self.thumb_span()
        if top <= event.y <= bottom:
            self.drag_start = (event.y, self.first)
            self.redraw()
        elif event.y < top:
            self.command("scroll", -1, "pages")
        else:
            self.command("scroll", 1, "pages")

    def on_drag(self, event):
        if self.drag_start is None:
            return
        start_y, start_first = self.drag_start
        moved = (event.y - start_y) / self.usable_height()
        self.command("moveto", start_first + moved)

    def on_release(self, event):
        self.drag_start = None
        self.redraw()

    def on_wheel(self, event):
        self.command("scroll", int(-event.delta / 40), "units")


class Viewer:
    def __init__(self, root, path):
        self.root = root
        self.path = path
        self.shown = ""            # the text currently in the window
        self.following = True      # keep scrolling to the newest line?
        self.search_open = False
        self.matches = []          # list of (start, end) positions
        self.match_index = -1

        title = os.path.basename(path)
        if title.endswith(".subs.log"):
            title = title[: -len(".subs.log")]
        root.title(title)
        root.geometry("760x520")
        root.configure(bg=BG)

        body_font = tkfont.Font(family=FONT_FAMILY, size=FONT_SIZE)
        ui_font = tkfont.Font(family=FONT_FAMILY, size=FONT_SIZE - 2)

        # -- search bar (hidden until Ctrl+F) --
        self.search_frame = tk.Frame(root, bg=BG)
        tk.Label(self.search_frame, text="Find:", bg=BG, fg=FG,
                 font=ui_font).pack(side="left", padx=(10, 4), pady=6)
        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(self.search_frame, textvariable=self.search_var,
                                     font=ui_font, bg="#FFFBF0", fg=FG,
                                     relief="solid", bd=1, insertbackground=FG)
        self.search_entry.pack(side="left", fill="x", expand=True, pady=6)
        self.search_status = tk.Label(self.search_frame, text="", bg=BG, fg=FG,
                                      font=ui_font, width=12)
        self.search_status.pack(side="left", padx=10)

        # -- text area with scrollbar --
        self.text_frame = tk.Frame(root, bg=BG)
        self.text_frame.pack(side="top", fill="both", expand=True)

        self.scrollbar = ThinScrollbar(self.text_frame, command=self.on_scrollbar)
        self.scrollbar.pack(side="right", fill="y")

        self.text = tk.Text(self.text_frame, wrap="word", bg=BG, fg=FG,
                            font=body_font, relief="flat", bd=0,
                            padx=14, pady=10, spacing1=3, spacing3=3,
                            highlightthickness=0, cursor="arrow",
                            selectbackground="#C9B27C", selectforeground=FG,
                            yscrollcommand=self.scrollbar.set)
        self.text.pack(side="left", fill="both", expand=True)

        # two columns: the timestamp, a tab, then the text.
        # the tab stop puts the text at `indent`. Tk takes lmargin1 (first
        # display line) from the line's first character, and lmargin2
        # (wrapped display lines) from the first character of that wrapped
        # part, which is in the subtitle text, so "cue" text carries it too.
        indent = body_font.measure("00:00:00,000") + COLUMN_GAP
        self.text.config(tabs=(indent,), state="disabled")
        self.text.tag_configure("timestamp", foreground=TIMESTAMP_FG,
                                lmargin1=0, lmargin2=indent)
        self.text.tag_configure("cue", lmargin2=indent)
        # "cont" = 2nd/3rd line of a multi-line subtitle: all in the text column
        self.text.tag_configure("cont", lmargin1=indent, lmargin2=indent)

        # colours for highlights; later tags are drawn on top of earlier ones
        self.text.tag_configure("latest", background=LATEST_BG)
        self.text.tag_configure("match", background=MATCH_BG)
        self.text.tag_configure("current_match", background=CURRENT_MATCH_BG)
        self.text.tag_raise("match", "latest")
        self.text.tag_raise("current_match", "match")
        self.text.tag_raise("sel")

        # -- "jump to latest" button, floating bottom-right over the text --
        self.jump_button = tk.Button(self.text_frame, text="\u2193  Latest",
                                     command=self.jump_to_latest, font=ui_font,
                                     bg=BUTTON_BG, fg=BUTTON_FG,
                                     activebackground=FG, activeforeground=BUTTON_FG,
                                     relief="flat", bd=0, padx=12, pady=4,
                                     cursor="hand2")

        # -- keys and mouse --
        root.bind("<Control-f>", self.open_search)
        root.bind("<Control-F>", self.open_search)
        root.bind("<F3>", self.next_match)
        root.bind("<Shift-F3>", self.prev_match)
        self.search_entry.bind("<Return>", self.next_match)
        self.search_entry.bind("<Shift-Return>", self.prev_match)
        self.search_entry.bind("<Escape>", self.close_search)
        self.text.bind("<Escape>", self.close_search)
        self.text.bind("<<Copy>>", self.copy_without_timestamps)
        self.search_var.trace_add("write", self.on_search_changed)

        # anything the user does to scroll: check whether they left the bottom
        self.text.bind("<1>", lambda e: self.text.focus_set())
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>",
                    "<Prior>", "<Next>", "<Up>", "<Down>",
                    "<Control-Home>", "<Control-End>"):
            self.text.bind(seq, self.after_user_scroll, add="+")

        self.poll()

    # ---- reading the file -------------------------------------------------

    def poll(self):
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                new = f.read()
        except OSError:
            new = None   # mid-write or missing: try again next time

        if new is not None:
            # only use complete lines; a half-written line waits for next time
            new = new[: new.rfind("\n") + 1]

        if new is not None and new != self.shown:
            self.text.config(state="normal")
            if new.startswith(self.shown):
                added = new[len(self.shown):]       # file only grew
            else:
                self.text.delete("1.0", "end")      # file was rewritten
                added = new
            for line in added.splitlines():
                self.insert_line(line)
            self.text.config(state="disabled")
            self.shown = new

            self.highlight_latest()
            self.refresh_search()
            if self.following:
                self.text.see("end")

        self.root.after(POLL_MS, self.poll)

    def insert_line(self, line):
        """Add one line from the file, split into the two columns."""
        m = CUE_LINE.match(line)
        if m:
            timestamp, text = m.group(1), m.group(2)
            # the tab goes inside the "timestamp" tag, so copying skips it too
            self.text.insert("end", timestamp + "\t", ("timestamp",), text + "\n", ("cue",))
        else:
            self.text.insert("end", line + "\n", ("cont",))

    def line_has_timestamp(self, line):
        return "timestamp" in self.text.tag_names(f"{line}.0")

    def highlight_latest(self):
        """Highlight the newest subtitle (all its lines)."""
        self.text.tag_remove("latest", "1.0", "end")
        last = int(self.text.index("end-1c").split(".")[0])

        # find the last line that has text
        line = last
        while line >= 1 and not self.text.get(f"{line}.0", f"{line}.end").strip():
            line -= 1
        if line < 1:
            return
        end_line = line

        # walk back to the line with the timestamp that starts this subtitle
        while line > 1 and not self.line_has_timestamp(line):
            line -= 1

        # "+1c" includes the newline, so the highlight spans the full width
        self.text.tag_add("latest", f"{line}.0", f"{end_line}.end+1c")

    # ---- copying ----------------------------------------------------------

    def copy_without_timestamps(self, event=None):
        """Ctrl+C: copy the selected text, leaving out the timestamp column."""
        ranges = self.text.tag_ranges("sel")
        if not ranges:
            return "break"
        pos, end = str(ranges[0]), str(ranges[1])

        # if the selection starts inside a timestamp, skip to its end
        if "timestamp" in self.text.tag_names(pos):
            pos = str(self.text.tag_prevrange("timestamp", f"{pos}+1c")[1])

        pieces = []
        while self.text.compare(pos, "<", end):
            ts = self.text.tag_nextrange("timestamp", pos, end)
            if not ts:
                pieces.append(self.text.get(pos, end))
                break
            ts_start, ts_end = str(ts[0]), str(ts[1])
            pieces.append(self.text.get(pos, ts_start))   # text before the timestamp
            pos = ts_end                                  # jump over the timestamp

        self.root.clipboard_clear()
        self.root.clipboard_append("".join(pieces).rstrip("\n"))
        return "break"

    # ---- following the newest line ------------------------------------------

    def at_bottom(self):
        return self.text.yview()[1] >= 0.999

    def set_following(self, value):
        self.following = value
        if value:
            self.jump_button.place_forget()
            self.text.see("end")
        else:
            self.jump_button.place(relx=1.0, rely=1.0, anchor="se", x=-14, y=-14)

    def on_scrollbar(self, *args):
        self.text.yview(*args)
        self.after_user_scroll()

    def after_user_scroll(self, event=None):
        # wait until Tk has actually scrolled, then look where we ended up
        self.root.after_idle(self.check_position)

    def check_position(self):
        if self.at_bottom():
            if not self.search_open:
                self.set_following(True)
        else:
            self.set_following(False)

    def jump_to_latest(self):
        self.set_following(True)

    # ---- search -----------------------------------------------------------

    def open_search(self, event=None):
        if not self.search_open:
            self.search_frame.pack(side="top", fill="x", before=self.text_frame)
            self.search_open = True
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")
        if self.search_var.get():
            self.find_all()
            self.goto_match(0)
        return "break"

    def close_search(self, event=None):
        if not self.search_open:
            return "break"
        self.search_frame.pack_forget()
        self.search_open = False
        self.clear_matches()
        self.search_status.config(text="")
        self.text.focus_set()
        return "break"

    def clear_matches(self):
        self.text.tag_remove("match", "1.0", "end")
        self.text.tag_remove("current_match", "1.0", "end")
        self.matches = []
        self.match_index = -1

    def find_all(self):
        """Mark every match of the search text (not case-sensitive)."""
        self.clear_matches()
        query = self.search_var.get()
        if not query:
            return
        count = tk.IntVar()
        start = "1.0"
        while True:
            pos = self.text.search(query, start, stopindex="end",
                                   nocase=True, count=count)
            if not pos or count.get() == 0:
                break
            end = f"{pos}+{count.get()}c"
            self.matches.append((pos, end))
            self.text.tag_add("match", pos, end)
            start = end

    def goto_match(self, index):
        if not self.matches:
            self.search_status.config(text="No matches" if self.search_var.get() else "")
            return
        # % wraps around: past the last match goes to the first, and back
        self.match_index = index % len(self.matches)
        self.show_current_match(scroll=True)

    def show_current_match(self, scroll):
        self.text.tag_remove("current_match", "1.0", "end")
        start, end = self.matches[self.match_index]
        self.text.tag_add("current_match", start, end)
        self.search_status.config(text=f"{self.match_index + 1} of {len(self.matches)}")
        if scroll:
            self.set_following(False)
            self.text.see(start)

    def next_match(self, event=None):
        if self.search_open:
            self.goto_match(self.match_index + 1)
        return "break"

    def prev_match(self, event=None):
        if self.search_open:
            self.goto_match(self.match_index - 1)
        return "break"

    def on_search_changed(self, *args):
        self.find_all()
        self.goto_match(0)

    def refresh_search(self):
        """After the text changed, re-mark matches without jumping around."""
        if not self.search_open or not self.search_var.get():
            return
        old_index = self.match_index
        self.find_all()
        if not self.matches:
            self.search_status.config(text="No matches")
            return
        self.match_index = min(max(old_index, 0), len(self.matches) - 1)
        self.show_current_match(scroll=False)


def dark_title_bar(root):
    """Ask Windows for a dark title bar. Does nothing on other systems."""
    try:
        import ctypes
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        dwm = ctypes.windll.dwmapi

        # dark mode title bar: attribute 20 on newer Windows 10/11, 19 on older 10
        on = ctypes.c_int(1)
        for attribute in (20, 19):
            if dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(on),
                                         ctypes.sizeof(on)) == 0:
                break

        # Windows 11 only: the exact colour (Windows wants it as 0x00BBGGRR)
        r = int(TITLE_BAR_BG[1:3], 16)
        g = int(TITLE_BAR_BG[3:5], 16)
        b = int(TITLE_BAR_BG[5:7], 16)
        colour = ctypes.c_int(r | (g << 8) | (b << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colour), ctypes.sizeof(colour))
    except Exception:
        pass


def main():
    if len(sys.argv) < 2:
        print('usage: pythonw viewer.py "<path to .subs.log>"')
        sys.exit(1)

    # sharp text on high-DPI screens (Windows only; harmless elsewhere)
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.withdraw()            # stay hidden until the title bar is dark
    Viewer(root, sys.argv[1])
    dark_title_bar(root)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()