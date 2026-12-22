"""SVG 几何工具。以根 SVG 用户坐标为基准，几何框不含描边、滤镜或裁剪。"""
import math
import re

_I = (1., 0., 0., 1., 0., 0.)
_NUM = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?')
_FUNC = re.compile(r'([a-zA-Z]+)\s*\(([^()]*)\)')
_PAR = re.compile(r'x(Min|Mid|Max)Y(Min|Mid|Max)')
_WS = re.compile(r'[\s,]*')
_ARITY = dict(M=2, L=2, H=1, V=1, T=2, Q=4, C=6, S=4, A=7)


def _finite(v):
    if not math.isfinite(v):
        raise ValueError("数值超出范围")
    return v


def _nums(s):
    vals = []
    for v in re.split(r'[\s,]+', s.strip()):
        if not _NUM.fullmatch(v):
            raise ValueError("数值列表格式异常")
        vals.append(_finite(float(v)))
    return vals


def _length(v, base):
    v = v.strip()
    if v.endswith('%'):
        if base is None:
            raise ValueError("百分比缺少参照尺寸")
        if not _NUM.fullmatch(v[:-1]):
            raise ValueError("百分比格式异常")
        return _finite(float(v[:-1]) * base / 100)
    if v.endswith('px'):
        v = v[:-2]
    if not _NUM.fullmatch(v):
        raise ValueError("坐标或长度单位不支持")
    return _finite(float(v))


def _mul(left, right):
    a, b, c, d, x, y = left
    p, q, r, s, u, v = right
    return (a*p+c*q, b*p+d*q, a*r+c*s, b*r+d*s, a*u+c*v+x, b*u+d*v+y)


def _tr(x, y):
    return (1, 0, 0, 1, x, y)


def _transform(matrix, text):
    if not text or text.strip() == 'none':
        return matrix
    end = 0
    for f in _FUNC.finditer(text):
        if text[end:f.start()].strip(' \r\n\t,'):
            raise ValueError('transform 格式异常')
        end = f.end()
        name, args = f.groups()
        n = _nums(args)
        if name == 'matrix' and len(n) == 6:
            m = n
        elif name == 'translate' and len(n) in (1, 2):
            m = _tr(n[0], n[1] if len(n) == 2 else 0)
        elif name == 'scale' and len(n) in (1, 2):
            m = n[0], 0, 0, n[-1], 0, 0
        elif name == 'rotate' and len(n) in (1, 3):
            angle = math.radians(n[0])
            c, s = math.cos(angle), math.sin(angle)
            m = c, s, -s, c, 0, 0
            if len(n) == 3:
                m = _mul(_tr(n[1], n[2]), _mul(m, _tr(-n[1], -n[2])))
        elif name in ('skewX', 'skewY') and len(n) == 1:
            t = math.tan(math.radians(n[0]))
            m = (1, 0, t, 1, 0, 0) if name == 'skewX' else (1, t, 0, 1, 0, 0)
        else:
            raise ValueError('transform 类型或参数异常')
        matrix = _mul(matrix, m)
    if not end or text[end:].strip():
        raise ValueError('transform 格式异常')
    return matrix


def _at(m, x, y):
    a, b, c, d, u, v = m
    return (_finite(a*x+c*y+u), _finite(b*x+d*y+v))


def _bounds(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)


def _rect(m, x, y, w, h):
    if w < 0 or h < 0:
        raise ValueError("宽高不能为负")
    return _bounds(_at(m, i, j) for i in (x, x+w) for j in (y, y+h))


def _view(element, matrix, w, h, root):
    box = element.get('viewBox')
    if box is not None:
        x, y, bw, bh = _nums(box)
        if bw <= 0 or bh <= 0:
            raise ValueError("viewBox 宽高异常")
        if root:
            return matrix, bw, bh, _rect(matrix, x, y, bw, bh)
    def size(name, base):
        value = element.get(name, '100%').strip()
        if value == 'auto' or (base is None and value.endswith('%')):
            return base
        return _length(value, base)

    width, height = size('width', w), size('height', h)
    if not root:
        matrix = _mul(matrix, _tr(_length(element.get('x','0'), w), _length(element.get('y','0'), h)))
    if width is None or height is None:
        if box is None:
            return matrix, width, height, None
        raise ValueError("缺少 SVG 视口尺寸")
    bbox = _rect(matrix, 0, 0, width, height)
    if box is None:
        return matrix, width, height, bbox
    sx, sy = width/bw, height/bh
    par = element.get('preserveAspectRatio','xMidYMid meet').split()
    if par and par[0] == 'defer':
        par.pop(0)
    if not par or len(par) > 2 or (len(par) == 2 and par[1] not in ('slice','meet')):
        raise ValueError("preserveAspectRatio 格式异常")
    dx = dy = 0
    if par[0] != 'none':
        match = _PAR.fullmatch(par[0])
        if not match:
            raise ValueError("preserveAspectRatio 对齐异常")
        sx = sy = (max if par[-1]=='slice' else min)(sx, sy)
        fx, fy = ({'Min':0,'Mid':.5,'Max':1}[v] for v in match.groups())
        dx, dy = fx*(width-bw*sx), fy*(height-bh*sy)
    return _mul(matrix, (sx,0,0,sy,dx-x*sx,dy-y*sy)), bw, bh, bbox


def _path(d, matrix):
    """读取各指令终点。曲线和弧仅返回首尾坐标，不以控制点推算包围框。"""
    i = 0
    x = y = 0.
    cmd, previous_move, pts, curves = '', None, [], False
    while i < len(d):
        i = _WS.match(d, i).end()
        if i == len(d):
            break
        if d[i].isalpha():
            cmd, i = d[i], i+1
        code = cmd.upper()
        if not pts and code != 'M':
            raise ValueError("路径缺少起点")
        if code == 'Z':
            cmd = ''
            x, y = previous_move
        else:
            if code not in _ARITY:
                raise ValueError("路径指令异常")
            n = []
            for j in range(_ARITY[code]):
                i = _WS.match(d, i).end()
                if code == 'A' and j in (3,4):
                    if i >= len(d) or d[i] not in '01':
                        raise ValueError("圆弧标志异常")
                    i += 1
                    continue
                match = _NUM.match(d, i)
                if not match:
                    raise ValueError("路径参数异常")
                n.append(_finite(float(match.group())))
                i = match.end()
            if code != 'V':
                x = (x if cmd.islower() else 0) + (n[-1] if code == 'H' else n[-2])
            if code != 'H':
                y = (y if cmd.islower() else 0) + n[-1]
            if code == 'M':
                previous_move, cmd = (x, y), ('l' if cmd == 'm' else 'L')
            curves |= code in 'CSQTA'
        pts.append(_at(matrix, x, y))
    if not pts:
        raise ValueError("路径为空")
    return pts[0], pts[-1], None if curves else _bounds(pts)


def geometry(element, parent_state=None):
    """按节点递归调用。返回传入子节点的状态，以及可直接序列化的几何结果。"""
    tag = element.tag.rsplit('}', 1)[-1]
    m, w, h = parent_state if parent_state is not None else (_I, None, None)
    info = dict(matrix=None, bbox=None, status='unknown', start=None, end=None, anchor=None)
    invalid = (None, None, None)
    if m is None:
        return invalid, info
    try:
        if re.search(r'(?:^|;)\s*transform(?:-origin)?\s*:', element.get('style',''), re.I) or element.get('transform-origin'):
            raise ValueError("CSS transform 或自定义旋转原点未解析")
        m = _transform(m, element.get('transform'))
        bbox = start = end = anchor = None
        status = 'transform'
        def xy(a='x', b='y'):
            return _length(element.get(a,'0'), w), _length(element.get(b,'0'), h)

        if tag == 'svg':
            m, w, h, bbox = _view(element, m, w, h, parent_state is None)
            status = 'viewport' if bbox else 'unknown'
        elif tag in ('rect','image','foreignObject','use'):
            x, y = xy()
            if tag == 'use':
                m = _mul(m, _tr(x, y))
                anchor = _at(m, 0, 0)
                status = 'anchor'
            if element.get('width') is not None and element.get('height') is not None:
                origin = (0, 0) if tag == 'use' else (x, y)
                bbox = _rect(m, *origin, *xy('width', 'height'))
                status = 'viewport' if tag == 'use' else 'shape'
        elif tag in ('circle', 'ellipse'):
            x, y = _at(m, *xy('cx', 'cy'))
            if tag == 'circle':
                diag = math.hypot(w, h)/math.sqrt(2) if w is not None and h is not None else None
                rx = ry = _length(element.get('r','0'), diag)
            else:
                rx, ry = xy('rx', 'ry')
            if min(rx,ry) < 0:
                raise ValueError("半径不能为负")
            u, v = math.hypot(m[0]*rx, m[2]*ry), math.hypot(m[1]*rx, m[3]*ry)
            bbox, status = (x-u, y-v, 2*u, 2*v), 'shape'
        elif tag in ('text','tspan'):
            if tag == 'text' or ('x' in element.attrib and 'y' in element.attrib):
                x, y = xy()
                dx, dy = xy('dx','dy')
                anchor, status = _at(m, x+dx, y+dy), 'anchor'
            else:
                status = 'unknown'
        elif tag == 'line':
            start, end = _at(m, *xy('x1','y1')), _at(m, *xy('x2','y2'))
            bbox, status = _bounds([start,end]), 'shape'
        elif tag in ('polyline','polygon'):
            vs = _nums(element.get('points',''))
            if len(vs) % 2:
                raise ValueError('points 坐标不完整')
            pts = [_at(m, x, y) for x,y in zip(vs[::2], vs[1::2])]
            start, end = pts[0], pts[0] if tag == 'polygon' else pts[-1]
            bbox, status = _bounds(pts), 'shape'
        elif tag == 'path':
            start, end, bbox = _path(element.get('d',''), m)
            status = 'shape' if bbox is not None else 'endpoints'

        def values(v, digits=6):
            return [round(_finite(n), digits) or 0 for n in v] if v is not None else None
        info.update(status=status, matrix=values(m,10), bbox=values(bbox),
                    start=values(start), end=values(end), anchor=values(anchor))
        return (m,w,h), info
    except (ValueError, OverflowError) as err:
        info['error'] = str(err)
        return invalid, info
