"""Original SVG layers for the native animated portraits, on a 360 × 380 canvas."""
from panel_profiles import PEOPLE

# Hair silhouettes stay above the brows, leaving the animated eyes and mouth clear.
FRINGES=(
    'M89 208Q60 155 93 108Q126 53 196 76Q260 52 282 136Q291 179 268 205Q266 145 210 110Q173 152 95 151Q102 174 89 208',
    'M86 207Q51 71 173 65Q274 51 279 157L269 207Q260 126 152 113Q144 146 100 164Z',
    'M87 208Q58 79 156 75Q251 41 272 130L269 202L248 129Q213 147 158 129L177 144L110 134Z',
    'M87 207Q43 65 193 65Q298 73 269 207L251 139L205 145L195 123L190 146L112 145Z',
    'M90 209Q52 54 180 70Q299 58 270 209L253 152Q202 143 180 101Q152 146 104 152Z',
    'M86 203L77 136Q79 113 103 100L89 77Q117 88 143 70Q180 45 216 68L233 60Q231 73 227 82Q283 85 271 202L253 136L222 114Q155 145 113 126L103 178Z',
    'M88 208Q64 143 93 105Q132 54 189 76Q266 54 279 141L268 206L252 136L212 117Q155 142 108 138L102 183Z',
    'M86 209Q49 92 138 72L137 60L181 71Q276 49 278 146L267 208L253 134L223 157L228 135L179 157L186 141L139 153L144 137L107 143Z',
    'M89 206L75 142Q95 81 160 91Q245 68 277 140L267 208L248 130Q164 148 113 129Z',
    'M88 207Q49 96 126 80L115 62Q201 94 238 66L230 83Q285 86 269 206L250 140L232 120Q183 143 132 119L108 140Z',
    'M89 199Q62 89 153 72Q274 48 278 148L269 203L247 138Q180 125 157 100Q130 143 104 146Z')
SKIN=(('#ffcb91','#df835a'),('#ffd7af','#d79069'),('#bc7654','#834332'),
      ('#ffdeb6','#e7a074'),('#d89966','#a55e40'),('#f6bb88','#ca7850'),
      ('#c68254','#874431'),('#ffcf9b','#e59c70'),('#ffdbbb','#df926a'),
      ('#ac694d','#773e31'),('#eab179','#c17452'))


def portrait(svg,index):
    person=PEOPLE[index]
    accent=person.accent
    base,shade=SKIN[index]
    for old,new in [('#71e3c8',accent),('#66d7c6',accent),('#8af1d5',accent),
                    ('#492d41',person.hair),('#ffcb91',base),('#df835a',shade),
                    ('#cb6c50',shade),('#e28964',shade)]:
        svg=svg.replace(old,new)
    head='<g id="head">'
    front=svg.index('<path d="M64 194')
    back=''
    if index in (0,10):
        back='<ellipse cx="211" cy="58" rx="56" ry="46" fill="url(#hair)"/>'
    if index in (1,3):
        back='<path d="M75 309Q36 49 179 62Q318 46 290 307L221 313L219 252H141L139 313Z" fill="url(#hair)"/>'
    if index==4:
        back=''.join(f'<circle cx="{x}" cy="87" r="45" fill="url(#hair)"/>' for x in (94,266))
    svg=svg[:svg.index(head)]+head+back+svg[front:]
    if person.male:
        svg=svg[:svg.index('<g fill="#ffde89">')]+svg[svg.index('<path id="jaw"'):]
        svg=svg.replace('L264 222C260 270 211 300 180 300C149 300 100 270 96 222Z',
            'L266 234Q261 273 212 299Q180 311 148 299Q101 274 94 234Z')
        svg=svg.replace('id="brows"','id="brows" stroke="#352235" stroke-width="5" stroke-linejoin="round"')
        svg=svg.replace('fill="url(#blush)"','fill="url(#blush)" opacity=".24"')
        svg=svg.replace('translate(135 197)','translate(135 197) scale(.93 .82)').replace('scale(-1 1)"/></g>','scale(-.93 .82)"/></g>')
    hair=f'<path fill="url(#hair)" d="{FRINGES[index]}"/>'
    if index in (2,8):
        hair+=''.join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{person.hair}"/>' for x,y,r in
            [(98,122,23),(113,99,28),(147,84,30),(176,99,35),(203,81,25),(234,97,34),(260,122,21)])
    else:
        strand=('M124 111Q165 123 205 96M146 103Q166 105 184 92' if index!=3 else
                'M153 91Q141 103 142 126M210 93L219 121')
        hair+=f'<path d="{strand}" stroke="white" opacity=".16" stroke-width="5" stroke-linecap="round" fill="none"/>'
    if index in (6,8):
        hair+=('<path d="M94 202Q118 249 155 236Q180 225 205 236Q245 245 266 202L265 239'
               'Q261 282 210 304Q180 315 150 304Q96 280 94 230Z '
               'M138 258Q179 213 222 258Q188 300 138 258Z" fill-rule="evenodd" '
               f'fill="{person.hair}" opacity="{.94 if index==6 else .52}"/>')
    if index==9:
        hair+='<path fill="#52515e" d="M146 282Q180 293 214 282L203 303L181 312L156 303Z"/>'
        hair+='<path fill="#545663" d="M96 150L111 133L99 193ZM264 154L248 134L262 194Z"/>'
    svg=svg[:svg.index('<path d="M86 204')]+hair+svg[svg.index('<g id="brows"'):]
    if index in (1,6,9,10):
        r=24 if index in (1,9) else 10
        glasses=('<g fill="none" stroke="#342435" stroke-width="5">'
                 f'<rect x="102" y="174" width="66" height="48" rx="{r}"/>'
                 f'<rect x="192" y="174" width="66" height="48" rx="{r}"/>'
                 '<path d="M168 191Q180 185 192 191M102 190L88 183M258 190L272 183"/></g>')
        svg=svg.replace('<g id="eyes">',glasses+'<g id="eyes">')
    return svg
