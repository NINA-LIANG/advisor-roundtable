"""共用的網路請求：連不上、逾時、下載到一半被切斷或伺服器 5xx／429 時，等 2、4、8 秒再試，最多 4 次。

證交所、櫃買中心的 API 盤後偶爾很慢，一次失敗就放棄會少一天資料。
4xx（網址錯、被拒）重試也沒用，直接丟出。
"""

import http.client
import http.cookiejar
import sys
import time
import urllib.error
import urllib.request

WAITS = (2, 4, 8)
UA = "Mozilla/5.0 (compatible; advisor-roundtable; +https://github.com/NINA-LIANG/advisor-roundtable)"


def with_cookies(req, timeout):
    """CR-034：證交所網站有時先回 307 轉址、要求帶著它給的 cookie 再來一次；
    urllib 預設不記 cookie，會在同一個網址來回轉到放棄（2026-12-01 起「HTTP Error 307」）。改用會記 cookie 的連線再試一次。"""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    with opener.open(req, timeout=timeout) as r:
        return r.read()


def fetch(url, data=None, headers=None, timeout=60, waits=WAITS):
    """回傳回應內容（bytes）；最後一次仍失敗就把例外丟給呼叫端"""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    for i, wait in enumerate((*waits, None), 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                try:
                    return with_cookies(req, timeout)
                except urllib.error.HTTPError as e2:
                    e = e2
                except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead) as e2:
                    e = urllib.error.URLError(e2)
            if not isinstance(e, urllib.error.HTTPError):
                if wait is None:
                    raise e
                err = e
            elif wait is None or (e.code < 500 and e.code != 429):
                raise e
            else:
                err = e
        # IncompleteRead：大檔（例如證交所 ISIN 清單約 5 MB）下載到一半連線被切斷，重抓通常就好
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead) as e:
            if wait is None:
                raise
            err = e
        print(f"retry {i}/{len(waits)}：{url[:90]}（{err}），{wait} 秒後再試", file=sys.stderr)
        time.sleep(wait)
