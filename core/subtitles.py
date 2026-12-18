"""Local podcast editing helpers adapted from OpenShorts. See NOTICE and LICENSE."""

import re

def merge_continuation_words(words):
    """Merge faster-whisper continuation fragments into their base word.

    faster-whisper marks a word boundary with a LEADING SPACE on each token.
    Compound-word fragments (e.g. "-Kanal.", ".200") arrive WITHOUT a leading
    space and belong to the preceding word. Without merging, "YouTube" and
    "-Kanal." get space-joined into "YouTube -Kanal." or split across subtitle
    blocks. We concatenate such fragments onto the previous word and extend its
    end time. Normal words keep their leading space, so real word boundaries
    (e.g. "ich habe") are never glued together.

    Returns a new list; the input dicts are not mutated.
    """
    merged = []
    for word in words:
        text = word.get("word", "")
        if merged and isinstance(text, str) and text and not text.startswith(" "):
            prev = merged[-1]
            prev["word"] = f"{prev.get('word', '')}{text}"
            if word.get("end") is not None:
                prev["end"] = word["end"]
        else:
            merged.append(dict(word))
    return merged

def _normalize_subtitle_word(value):
    return " ".join(str(value or "").split())

def _studio_blocks(words, clip_seconds, max_chars, max_duration):
    """Balance short speech groups and hold their last frame through brief gaps."""
    n=len(words)
    best=[float('inf')]*n+[0.]
    stop=[n]*n
    weak={'a','an','is','was','the','but','of','and','or','your','my','their','that','with',
          'until','to','it','so','you','we','i','would','should','could','on','in','if','for'}
    for i in range(n-1,-1,-1):
        for j in range(i+1,min(i+6,n)+1):
            a,b=words[i],words[j-1]
            if b['section']!=a['section']:break
            text=' '.join(w['word'] for w in words[i:j])
            duration=b['end']-a['start']
            if j>i+1:
                prev=words[j-2]
                if (len(text)>max_chars or duration>max_duration+.33 or
                        b['start']-prev['end']>.42):break
            # Prefer a full stop, except when it would flash a tiny cue.
            across=sum(w['word'].endswith(('.','!','?')) for w in words[i:j-1])
            score=1.5+max(0,11-len(text))*.19+max(0,.46-duration)*8+across*9
            room=min(.19,max(0,(words[j]['start'] if j<n else clip_seconds)-b['end']))
            score+=13*max(0,len(text)/19-duration-room)**1.3
            if j<n and words[j]['word'][:1] in (',','.',':','?','!'):score+=5
            score+=max(0,.34-duration)*60
            if j==i+1:score+=2.7
            if b['word'].lower() in weak:score+=1.25
            if b['word'].endswith((',','!','.', '?')):score-=.9
            if j<n and words[j]['start']-b['end']>.2:score-=.65
            if score+best[j]<best[i]:best[i],stop[i]=score+best[j],j
    blocks=[]
    i=0
    while i<n:
        j=stop[i]
        group=words[i:j]
        last=group[-1]
        limit=words[j]['start'] if j<n else clip_seconds
        if j<n and words[j]['section']!=last['section']:
            limit=min(limit,last.get('section_end',last['end']))
        hold=.28 if j==n else .21
        last['end']=min(limit,last['end']+hold)
        blocks.append(group)
        i=j
    _hold_short_cues(blocks,.31)
    # Dense runs sometimes share one donor. Spread the spare frames fairly.
    _hold_short_cues(blocks,.26)
    # Share spare display time. In dense runs balance neighbouring reading
    # rates. Limit shifts relative to the original cue, not the previous pass.
    sizes=[len(' '.join(w['word'] for w in g)) for g in blocks]
    origins=[g[0]['start'] for g in blocks]
    for i in range(1,len(blocks)):
        l,r=blocks[i-1],blocks[i]
        a,b=l[-1],r[0]
        if a['section']!=b['section']:continue
        need=max(.42,sizes[i]/19.6)-(r[-1]['end']-b['start'])
        if need>0 and b['start']>a['end']:
            b['start']=max(a['end'],b['start']-min(.105,need))
    for turn in range(4):
        for i in (range(1,len(blocks)) if turn%2==0 else range(len(blocks)-1,0,-1)):
            l,r=blocks[i-1],blocks[i]
            a,b=l[-1],r[0]
            if a['section']!=b['section'] or abs(a['end']-b['start'])>.0001:continue
            x,y=l[0]['start'],r[-1]['end']
            nl,nr=max(.40,sizes[i-1]/19.65),max(.40,sizes[i]/19.65)
            if a['end']-x>=nl and y-b['start']>=nr:continue
            target=x+(y-x)*nl/(nl+nr)
            if y-x>=nl+nr:target=min(y-nr,max(x+nl,b['start']))
            lo=max(origins[i]-.115,a['start']+.055,x+min(.36,a['end']-x))
            hi=min(origins[i]+.115,b['end']-.055,y-min(.36,y-b['start']))
            if lo<hi:a['end']=b['start']=round(max(lo,min(hi,target)),6)
    # Borrowing time rounds to 5 decimals, while the tempo map uses 6.
    # Share the exact boundary before converting to SRT ms and ASS centis.
    for prev,nxt in zip(blocks,blocks[1:]):
        if 0 < prev[-1]['end']-nxt[0]['start'] < .0001:
            prev[-1]['end']=nxt[0]['start']
    return _dense_pairs(blocks,max_chars)

def _dense_pairs(blocks,max_chars):
    """Show two short lines together when a rapid phrase would flash past."""
    out=[]
    i=0
    while i<len(blocks):
        g=blocks[i]
        if i+1<len(blocks) and max_chars>=14:
            h=blocks[i+1]
            a,b=g[-1],h[0]
            length=lambda x:len(' '.join(w['word'] for w in x))
            span=lambda x:x[-1]['end']-x[0]['start']
            if (a['section']==b['section'] and 0<=b['start']-a['end']<.065 and
                    not a['word'].endswith(('.','!','?')) and len(g)+len(h)<=8
                    and .68<=h[-1]['end']-g[0]['start']<=1.48
                    and max(length(g),length(h))<=max_chars and min(length(g),length(h))>=6
                    and min(length(g)/span(g),length(h)/span(h))>=17.5
                    and (max(length(g)/span(g),length(h)/span(h))>24 or min(span(g),span(h))<.38)):
                b['new_line']=True
                g=g+h
                i+=1
        out.append(g)
        i+=1
    return out

def _lines(group,parts,br):
    return ''.join((br if w.get('new_line') else ' ' if i else '')+s
                   for i,(w,s) in enumerate(zip(group,parts)))

def _hold_short_cues(blocks,target):
    """Borrow display time from adjacent cues in the same cut only.

    These are copies. The cut list, acoustic word times and zoom cues stay intact.
    Keep the highlight visible for at least 50 ms per token when lending time.
    """
    def fit(group, start, end):
        left=start
        for i,w in enumerate(group):
            limit=end-.05*(len(group)-1-i)
            a=start if i==0 else max(left,min(w['start'],limit-.05))
            b=end if i==len(group)-1 else max(a+.05,min(w['end'],limit))
            w.update(start=round(a,5),end=round(b,5))
            left=b
    for i,g in enumerate(blocks):
        a,b=g[0]['start'],g[-1]['end']
        if b-a>=target:continue
        prev=blocks[i-1] if i and blocks[i-1][-1]['section']==g[0]['section'] else None
        nxt=blocks[i+1] if i+1<len(blocks) and blocks[i+1][0]['section']==g[0]['section'] else None
        room_l=min(.17,max(0,a-prev[0]['start']-target)) if prev else 0
        room_r=min(.20,max(0,nxt[-1]['end']-b-target)) if nxt else 0
        need=target-(b-a)
        right=min(room_r,max(need*.6,need-room_l))
        left=min(room_l,need-right)
        if left+right<.00001:continue
        if prev and prev[-1]['end']>a-left:
            fit(prev,prev[0]['start'],a-left)
        if nxt and nxt[0]['start']<b+right:
            fit(nxt,b+right,nxt[-1]['end'])
        fit(g,a-left,b+right)

def _collect_word_blocks(transcript, clip_start, clip_end, max_chars=20, max_duration=2.0):
    """
    Flatten transcript words for a clip range and group them into short blocks
    suitable for vertical video. Returns a list of blocks; each block is a list
    of {'word', 'start', 'end'} dicts with times relative to the clip.

    Continuation fragments are merged defensively here too, because transcripts
    from old jobs on disk store unmerged tokens (the leading space is still
    present, so the boundary signal survives).
    """
    flat_words = []
    for segment in transcript.get('segments', []):
        flat_words.extend(segment.get('words', []))
    flat_words = merge_continuation_words(flat_words)

    words = []
    for word_info in flat_words:
        if word_info.get('end', 0) > clip_start and word_info.get('start', 0) < clip_end:
            cleaned_word = _normalize_subtitle_word(word_info.get('word', ''))
            if not cleaned_word:
                continue
            words.append({
                'word': cleaned_word,
                'section': word_info.get('section'),
                'section_end': word_info.get('section_end',word_info['end'])-clip_start,
                'start': max(0, word_info['start'] - clip_start),
                'end': max(0, word_info['end'] - clip_start),
            })

    if words and words[0].get('section') is not None:
        return _studio_blocks(words,clip_end-clip_start,max_chars,max_duration)
    blocks = []
    current_block = []
    block_start = None

    for word in words:
        if not current_block:
            current_block = [word]
            block_start = word['start']
            continue

        current_text_len = sum(len(w['word']) + 1 for w in current_block)
        duration = word['end'] - block_start

        if current_text_len + len(word['word']) > max_chars or duration > max_duration:
            blocks.append(current_block)
            current_block = [word]
            block_start = word['start']
        else:
            current_block.append(word)

    if current_block:
        blocks.append(current_block)
    return blocks

def generate_srt(transcript, clip_start, clip_end, output_path, max_chars=20, max_duration=2.0):
    """
    Generates an SRT file from the transcript for a specific time range.
    Groups words into short lines suitable for vertical video.
    """
    blocks = _collect_word_blocks(transcript, clip_start, clip_end, max_chars, max_duration)
    if not blocks:
        return False

    srt_content = ""
    for index, block in enumerate(blocks, 1):
        text = _lines(block,[w['word'] for w in block],'\n').strip()
        srt_content += format_srt_block(index, block[0]['start'], block[-1]['end'], text)

    # Write UTF-8 with BOM so Windows/FFmpeg subtitle readers reliably detect Unicode text.
    with open(output_path, 'w', encoding='utf-8-sig') as f:
        f.write(srt_content)

    return True

SAFE_MARGIN_V = 43

def _ass_time(seconds):
    """Format seconds as ASS timestamp H:MM:SS.cc (centiseconds)."""
    whole,centis=divmod(round(max(0,seconds)*100),100)
    hours,rem=divmod(whole,3600)
    minutes,secs=divmod(rem,60)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"

def _hex_to_ass_inline_color(hex_color, fallback="FFFFFF"):
    """Convert #RRGGBB to the &HBBGGRR& form used by inline \\c override tags."""
    hex_digits = str(hex_color or "").lstrip('#')
    if not _HEX_COLOR_RE.match(hex_digits):
        hex_digits = fallback
    r = hex_digits[0:2]
    g = hex_digits[2:4]
    b = hex_digits[4:6]
    return f"&H{b}{g}{r}&".upper()

def _escape_ass_text(text):
    """Neutralize characters that would start ASS override blocks."""
    return str(text).replace('\\', '/').replace('{', '(').replace('}', ')')

def _dim_hex_color(hex_color, opacity, fallback="FFFFFF"):
    """Fully-opaque 'dimmed' variant of a color (scaled toward black).

    Dimming via alpha looks muddy in ASS: libass draws the outline as a
    filled shape UNDER the fill, so a semi-transparent white fill blends
    with its own black outline into dark grey. Scaling the RGB instead
    keeps the text crisp on every player."""
    hex_digits = str(hex_color or "").lstrip('#')
    if not _HEX_COLOR_RE.match(hex_digits):
        hex_digits = fallback
    # Gentle curve: even strong dimming stays a readable light silver, matching
    # the airy look of browser-alpha dimming over bright video.
    factor = 0.5 + 0.5 * _clamp_number(opacity, 0.05, 1.0, 1.0)
    r = min(255, round(int(hex_digits[0:2], 16) * factor))
    g = min(255, round(int(hex_digits[2:4], 16) * factor))
    b = min(255, round(int(hex_digits[4:6], 16) * factor))
    return f"{r:02X}{g:02X}{b:02X}"

def generate_ass(transcript, clip_start, clip_end, output_path,
                 max_chars=20, max_duration=2.0, alignment='bottom',
                 fontsize=16, font_name="Verdana", font_color="#FFFFFF",
                 border_color="#000000", border_width=2,
                 highlight_color="#FFD700", bg_color="#000000", bg_opacity=0.0,
                 effect="none", base_opacity=1.0, uppercase=False,
                 margin_v=SAFE_MARGIN_V, split_ranges=None,
                 reveal=False, shadow=0, accent_words=(), static=False):
    """
    Generates a karaoke-style ASS file: each block is shown like the SRT path,
    but the currently spoken word is rendered in highlight_color (modern
    TikTok/CapCut caption look). One dialogue event per word, back to back, so
    the highlight moves with the audio without flicker.

    effect: "none" | "glow" (neon shine around the active word) |
            "pop" (active word scales up) | "box" (thick colored outline) |
            "highlight" (active word on a solid box in highlight_color, the
            CapCut / Submagic look).
    base_opacity: opacity of the non-active words — dimmed base text is the
    modern captioneer look (e.g. 0.4).
    reveal: words not spoken yet are invisible, so the line builds up word
    by word (Hormozi style). They keep their slot (alpha, not removal), so
    the line never reflows while it fills.
    shadow: drop shadow depth in PlayRes units (0 = none). With border_width
    0 it is the soft "clean" look; a hard outline does not need it.
    max_chars=1 puts one word on screen at a time.
    """
    blocks = _collect_word_blocks(transcript, clip_start, clip_end, max_chars, max_duration)
    if not blocks:
        return False

    # Match the SRT burn path: PlayResY 288 keeps font sizes consistent.
    final_fontsize = int(_clamp_number(fontsize, 10, 200, 16) * 0.85)
    if final_fontsize < 10:
        final_fontsize = 10

    align_map = {'top': 8, 'middle': 5, 'bottom': 2}
    ass_alignment = align_map.get(str(alignment).lower(), 2)

    # On a SPLIT scene the two speakers are stacked and the seam between the
    # halves (exactly mid-frame) is the one place the text covers nobody, so
    # every word event inside such a stretch is anchored there with an inline
    # \an5, per event rather than per style: a clip mixes stacked and single
    # shots, and the text moves with the cut. ``split_ranges`` is a list of
    # (start, end) in clip seconds (layout_ranges.split_ranges); the style's
    # own alignment still rules everywhere else. Only the ASS path can do
    # this: SRT burns carry one alignment for the whole file.
    seam_ranges = [(float(a), float(b)) for a, b in (split_ranges or [])]

    def seam_prefix(t):
        return "{\\an5}" if any(a <= t < b for a, b in seam_ranges) else ""

    safe_font = _sanitize_font_name(font_name)
    base_opacity = _clamp_number(base_opacity, 0.05, 1.0, 1.0)
    # Dim inactive words via a fully-opaque scaled color (NOT alpha — see
    # _dim_hex_color); the active word overrides the color inline.
    primary_colour = hex_to_ass_color(_dim_hex_color(font_color, base_opacity), 1.0)
    bg_opacity = _clamp_number(bg_opacity, 0.0, 1.0, 0.0)
    border_width = _clamp_number(border_width, 0, 10, 2)
    shadow = int(_clamp_number(shadow, 0, 6, 0))

    if bg_opacity > 0:
        border_style = 3
        outline_colour = hex_to_ass_color(bg_color, bg_opacity, fallback="000000")
        outline_width = 1
    else:
        border_style = 1
        outline_colour = hex_to_ass_color(border_color, 1.0, fallback="000000")
        # 0 is a real choice now (the shadow-only "clean" look); before the
        # slider's "None" still drew a 1px outline. Without a shadow keep the
        # old floor, or white text on a white wall disappears.
        outline_width = int(border_width) if shadow else max(1, int(border_width))

    back_colour = hex_to_ass_color("#000000", 0.55 if shadow else 0.0)
    highlight_inline = _hex_to_ass_inline_color(highlight_color, fallback="FFD700")

    # Inline override tags for the active word; {\r} after it resets to the
    # (dimmed) style so the rest of the block stays untouched.
    if effect == "glow":
        glow_bord = max(3, int(outline_width) + 2)
        active_prefix = (f"{{\\c&HFFFFFF&\\3c{highlight_inline}"
                         f"\\bord{glow_bord}\\blur4}}")
    elif effect == "box":
        box_bord = max(4, int(outline_width) + 3)
        active_prefix = (f"{{\\c&HFFFFFF&\\3c{highlight_inline}"
                         f"\\bord{box_bord}\\blur0}}")
    elif effect == "highlight":
        # A second style with BorderStyle 3 draws an opaque box around just
        # the active word (libass boxes each style run separately). The text
        # on it flips to black when the box is light, or yellow would carry
        # white text nobody can read.
        active_prefix = "{\\rActive}"
    elif effect == "pop":
        # Gentle pop. The old 75->112 range started the word so small that any
        # frame caught mid-animation read as a sizing bug rather than a beat.
        active_prefix = (f"{{\\c{highlight_inline}"
                         f"\\fscx90\\fscy90\\t(0,110,\\fscx108\\fscy108)}}")
    else:
        active_prefix = f"{{\\c{highlight_inline}}}"

    active_style = ""
    if effect == "highlight":
        box_colour = hex_to_ass_color(highlight_color, 1.0, fallback="FFD700")
        on_box = "#000000" if _luminance(highlight_color) > 0.6 else font_color
        # Padding scales with the text so the box keeps its shape at any size.
        pad = max(2, round(final_fontsize * 0.12))
        active_style = (
            f"Style: Active,{safe_font},{final_fontsize},"
            f"{hex_to_ass_color(on_box, 1.0)},{hex_to_ass_color(on_box, 1.0)},"
            f"{box_colour},{box_colour},1,0,0,0,100,100,0,0,3,{pad},0,"
            f"{ass_alignment},10,10,{int(_clamp_number(margin_v, 0, 200, SAFE_MARGIN_V))},1\n"
        )

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResY: 288\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{safe_font},{final_fontsize},{primary_colour},{primary_colour},"
        f"{outline_colour},{back_colour},1,0,0,0,100,100,0,0,{border_style},"
        f"{outline_width},{shadow},{ass_alignment},10,10,{int(_clamp_number(margin_v, 0, 200, SAFE_MARGIN_V))},1\n"
        f"{active_style}"
        "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    events = []
    for block in blocks:
        prefix=seam_prefix(block[0]['start'])
        # Long indivisible words should fit the same column without truncation.
        if block[0].get('section') is not None and len(block)==1 and len(block[0]['word'])>max_chars:
            prefix+=r"{\fscx"+str(max(55,round(100*max_chars/len(block[0]['word']))))+"}"
        if static:
            text=_lines(block,[_escape_ass_text(w['word']) for w in block],r'\N')
            if uppercase:text=text.upper()
            events.append(f"Dialogue: 0,{_ass_time(block[0]['start'])},{_ass_time(block[-1]['end'])},Default,,0,0,0,,"
                          f"{prefix}{text}")
            continue
        for i, word in enumerate(block):
            # Event runs until the next word starts (no flicker in gaps);
            # the last word holds until the block ends.
            ev_start = block[0]['start'] if i == 0 else word['start']
            ev_end = block[i + 1]['start'] if i < len(block) - 1 else block[-1]['end']
            if ev_end <= ev_start:
                continue

            parts = []
            for j, other in enumerate(block):
                text = _escape_ass_text(other['word'])
                if uppercase:
                    text = text.upper()
                token = re.sub(r"[^\w']","",other['word'].lower().replace('’',"'"))
                if token in accent_words:
                    accent = r"{\c&HA7FF49&\3c&H261509&}" if j == i else r"{\c&HDDF473&}"
                    parts.append(f"{accent}{text}{{\\r}}")
                elif j == i:
                    parts.append(f"{active_prefix}{text}{{\\r}}")
                elif reveal and j > i:
                    parts.append(f"{{\\alpha&HFF&}}{text}{{\\r}}")
                else:
                    parts.append(text)

            shown=_lines(block,parts,r'\N')
            events.append(
                f"Dialogue: 0,{_ass_time(ev_start)},{_ass_time(ev_end)},Default,,0,0,0,,"
                f"{prefix if len(block)==1 else seam_prefix(ev_start)}{shown}"
            )

    if not events:
        return False

    with open(output_path, 'w', encoding='utf-8-sig') as f:
        f.write(header + "\n".join(events) + "\n")

    return True

def format_srt_block(index, start, end, text):
    def format_time(seconds):
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds - int(seconds)) * 1000)
        return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

    return f"{index}\n{format_time(start)} --> {format_time(end)}\n{text}\n\n"

_HEX_COLOR_RE = re.compile(r'^[0-9A-Fa-f]{6}$')

_FONT_NAME_RE = re.compile(r'[^A-Za-z0-9 _-]')

def hex_to_ass_color(hex_color, opacity=1.0, fallback="FFFFFF"):
    """Convert #RRGGBB to ASS &HAABBGGRR format. opacity: 0.0=transparent, 1.0=opaque.

    Invalid hex (e.g. "#GGGGGG", None, wrong length) falls back to `fallback`
    instead of raising, so a bad color from the client can't 500 the request.
    """
    hex_digits = str(hex_color or "").lstrip('#')
    if not _HEX_COLOR_RE.match(hex_digits):
        hex_digits = fallback
    opacity = _clamp_number(opacity, 0.0, 1.0, 1.0)
    r = int(hex_digits[0:2], 16)
    g = int(hex_digits[2:4], 16)
    b = int(hex_digits[4:6], 16)
    alpha = round((1.0 - opacity) * 255)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"

def _luminance(hex_color):
    """Relative brightness 0-1 of #RRGGBB (Rec. 601 weights); 1.0 if invalid."""
    hex_digits = str(hex_color or "").lstrip('#')
    if not _HEX_COLOR_RE.match(hex_digits):
        return 1.0
    r, g, b = (int(hex_digits[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255

def _clamp_number(value, lo, hi, default):
    """Coerce value to float and clamp to [lo, hi]; use default if not numeric."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        num = float(default)
    return max(lo, min(hi, num))

def _sanitize_font_name(name):
    """Strip anything but [A-Za-z0-9 _-] so the font name can't inject extra
    ASS override fields (commas/braces/backslashes) into force_style."""
    cleaned = _FONT_NAME_RE.sub('', str(name or '')).strip()
    return cleaned or "Verdana"
