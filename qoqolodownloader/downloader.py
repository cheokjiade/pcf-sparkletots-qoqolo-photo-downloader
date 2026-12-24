import html
import os
import re
import shutil
import sys
import time
import logging
from datetime import datetime
from urllib.parse import unquote, urlparse

import requests
from dateutil import parser
from dateutil.parser import ParserError
from selenium import webdriver
from selenium.common import ElementNotInteractableException, ElementClickInterceptedException
from selenium.common import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from pathvalidate import sanitize_filename, sanitize_filepath
from jproperties import Properties
import piexif
import piexif.helper

logger = logging.getLogger(__name__)


def load_config(config_path):
    """Load config.properties from the given path. Returns a plain dict."""
    configs = Properties()
    with open(config_path, 'rb') as config_file:
        configs.load(config_file)
    config = {key: configs.get(key).data for key in configs}
    # a blank year means the current one
    config["signin_year_to_download"] = config.get("signin_year_to_download") or str(datetime.now().year)
    return config


def save_config(config_path, config):
    """Write config dict back to a .properties file."""
    header = (
        "#depends on the layout of the portal's pages, which can change without notice\n"
        "\n"
    )
    props = Properties()
    for key, value in config.items():
        props[key] = value
    with open(config_path, 'wb') as f:
        f.write(header.encode('utf-8'))
        props.store(f, strip_meta=False)


def setup_directories(config, base_dir=None):
    """Create output directories. Returns (checkinout_dir, activities_dir, announcements_dir).
    If base_dir is None, uses CWD (preserving CLI behavior)."""
    childname_dir = str(config["childname"]).replace(" ", "_").lower()
    parent = os.path.join(base_dir or "", childname_dir, config["signin_year_to_download"])
    dirs = tuple(os.path.join(parent, name) for name in ("checkinout", "activities", "announcements"))
    for path in dirs:
        os.makedirs(path, exist_ok=True)
    return dirs


def find_chrome():
    """Return the path of an installed Chrome/Chromium, or None."""
    if sys.platform == "win32":
        import winreg
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                path = winreg.QueryValue(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
            except OSError:
                continue
            if os.path.exists(path):
                return path
        return None
    if sys.platform == "darwin":
        path = "/Applications/Google Chrome.app"
        return path if os.path.exists(path) else None
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")
    return next(filter(None, map(shutil.which, names)), None)


def create_driver():
    """Launch Chrome WebDriver and return the driver instance."""
    return webdriver.Chrome()


def _default_log(message):
    logger.info(message)
    print(message)


def _sleep(config):
    time.sleep(int(config["default_sleep_time"]))


def _session(driver):
    s = requests.session()
    s.headers["User-Agent"] = driver.execute_script("return navigator.userAgent")
    for cookie in driver.get_cookies():
        # keep the domain, so the login cookie is never sent to another site
        s.cookies.set(cookie["name"], cookie["value"], domain=cookie["domain"], path=cookie["path"])
    return s


def _fetch(session, url, file_path):
    """Save url to file_path and return the response headers. Raises if the portal sends an error or a web page instead of a file."""
    part = file_path + ".part"
    with session.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        if response.headers.get("Content-Type", "").startswith("text/html"):
            raise ValueError("the portal returned a web page instead of a file")
        with open(part, "wb") as out_file:
            for chunk in response.iter_content(1 << 16):
                out_file.write(chunk)
    os.replace(part, file_path)
    return response.headers


def _stamp(file_path, when, comment, log_fn):
    """Put the date and comment in a photo's EXIF, and the date on the file itself."""
    if file_path.lower().endswith((".jpg", ".jpeg")):
        try:
            exif_dict = piexif.load(file_path)
            new_date = when.strftime("%Y:%m:%d %H:%M:%S")
            exif_dict['0th'][piexif.ImageIFD.DateTime] = new_date
            exif_dict['Exif'][piexif.ExifIFD.DateTimeOriginal] = new_date
            exif_dict['Exif'][piexif.ExifIFD.DateTimeDigitized] = new_date
            exif_dict['Exif'][piexif.ExifIFD.UserComment] = piexif.helper.UserComment.dump(comment, 'unicode')
            piexif.insert(piexif.dump(exif_dict), file_path)
        except Exception as e:
            # the photo itself is fine, e.g. a PNG named .jpg or EXIF that piexif cannot rewrite
            log_fn(f"Saved without photo date: {file_path} ({e})")
    os.utime(file_path, (when.timestamp(),) * 2)


def download_image(image_url, file_path, selenium_driver, exif_datetime, exif_comment, log_fn=None):
    log_fn = log_fn or _default_log
    _fetch(_session(selenium_driver), image_url, file_path)
    _stamp(file_path, exif_datetime, exif_comment, log_fn)
    log_fn("Downloaded " + file_path)


def match_child(names, wanted):
    """Return the one name in names that is the wanted child. Raises ValueError unless exactly one fits."""
    def words(name):
        return re.findall(r"\w+", name.casefold())

    names = list(dict.fromkeys(names))
    matches = [n for n in names if words(n) == words(wanted)]
    if not matches and words(wanted):
        # the site may show more than was typed, e.g. a class after the name
        matches = [n for n in names if set(words(wanted)) <= set(words(n))]
    if len(matches) != 1:
        problem = "matches more than one child" if matches else "was not found"
        raise ValueError(f"Child name '{wanted}' {problem}, so nothing was downloaded. "
                         f"Use one of these names: {', '.join(names) or '(no names found on the page)'}")
    return matches[0]


def child_menu(driver):
    """Return [(name, element)] from the portal's child menu, or None if the account has no menu."""
    try:
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "mychild-cnt")))
    except TimeoutException:
        return None
    try:
        # the page loads the children into the menu a moment after it opens
        items = WebDriverWait(driver, 20).until(
            lambda d: d.find_elements(By.XPATH, "//*[@id='mychild-cnt']//li[not(.//li)]"))
    except TimeoutException:
        raise ValueError("The portal's list of children did not load. Try again.") from None
    # textContent, unlike .text, also works while the menu is collapsed
    named = [(" ".join((i.get_attribute("textContent") or "").split()), i) for i in items]
    return [(name, item) for name, item in named if name]


def select_child(driver, wanted, log_fn):
    """Select the child and confirm the portal switched, or raise rather than use the wrong child."""
    menu = child_menu(driver)
    if menu is None:
        log_fn("No child menu on this account, assuming there is only one child.")
        return
    chosen = match_child([name for name, _ in menu], wanted)
    item = next(i for name, i in menu if name == chosen)
    target = next(iter(item.find_elements(By.XPATH, ".//a")), item)
    try:
        target.click()
    except (ElementNotInteractableException, ElementClickInterceptedException):
        driver.execute_script("arguments[0].click()", target)

    # every page shows the selected child's name in the top bar
    shown = "return [...document.querySelectorAll('a.dropdown-toggle')].map(a => a.textContent)"
    try:
        WebDriverWait(driver, 20).until(
            lambda d: chosen in [" ".join(t.split()) for t in d.execute_script(shown)])
    except TimeoutException:
        raise ValueError(f"Could not confirm that the portal switched to {chosen}, so nothing was downloaded.") from None
    log_fn(f"Selected child: {chosen}")


def do_login(driver, config, log_fn=None):
    """Navigate to login page, fill credentials, submit."""
    if log_fn is None:
        log_fn = _default_log

    driver.get(config["page_login"])
    _sleep(config)
    #fill up login form
    login_name = driver.find_element(By.NAME, 'name')
    login_name.send_keys(config["username"])
    login_password = driver.find_element(By.NAME, 'password')
    login_password.send_keys(config["password"])
    login_password.submit()
    _sleep(config)

    if any(e.is_displayed() for e in driver.find_elements(By.NAME, 'password')):
        raise ValueError("Login failed. Check the username and password.")


def download_checkin_photos(driver, config, checkinout_dir, log_fn=None, progress_fn=None, cancel_event=None):
    """Download all check-in/check-out photos for configured months."""
    if log_fn is None:
        log_fn = _default_log

    months = config["signin_months_to_download"].split(',')
    year = config["signin_year_to_download"]
    total_months = len(months)
    photos_downloaded = 0

    for month_idx, month in enumerate(months):
        if cancel_event and cancel_event.is_set():
            return

        driver.get(config["page_checkin"] + month + "-" + year)
        _sleep(config)
        try:
            signin_table = driver.find_element(By.XPATH, config["xpath_signin_table"])
        except NoSuchElementException as e:
            log_fn(f"No sign in/out for the month {month}")
            if progress_fn:
                progress_fn(month_idx + 1, total_months)
            continue
        signin_rows = signin_table.find_elements(By.XPATH, ".//tr")
        #iterate through all the rows of the table
        for signin_row in signin_rows:
            if cancel_event and cancel_event.is_set():
                return
            try:
                signin_row_columns = signin_row.find_elements(By.XPATH, ".//td")
                #find the sign in and out values
                is_signin = is_signout = True
                try:
                    sign_in_date_text = parser.parse(signin_row_columns[1].text)
                except ParserError as e:
                    is_signin = False
                    log_fn(f"Failed to parse signin date time: {e}")
                try:
                    sign_out_date_text = parser.parse(signin_row_columns[4].text)
                except ParserError as e:
                    is_signout = False
                    log_fn(f"Failed to parse signout date time: {e}")
                signin_row.find_element(By.XPATH, ".//button").click()
                _sleep(config)
                #open popup
                photos_elements = driver.find_elements(By.XPATH, "//div[@class='form-group' and .//label[contains(text(), 'Photo')]]")
                if is_signin:
                    photo_src = photos_elements[0].find_element(By.XPATH, './/img').get_attribute("src")
                    download_image(photo_src, os.path.join(checkinout_dir, sanitize_filepath(sign_in_date_text.strftime("%Y-%m-%d_%H%M%S") + "_signin.jpg")), driver, sign_in_date_text, "Check-in on " + sign_in_date_text.strftime("%Y:%m:%d %H:%M:%S"), log_fn)
                    photos_downloaded += 1
                if is_signout:
                    photo_src = photos_elements[1].find_element(By.XPATH, './/img').get_attribute("src")
                    download_image(photo_src, os.path.join(checkinout_dir, sanitize_filepath(sign_out_date_text.strftime("%Y-%m-%d_%H%M%S") + "_signout.jpg")), driver, sign_out_date_text, "Check-out on " + sign_out_date_text.strftime("%Y:%m:%d %H:%M:%S"), log_fn)
                    photos_downloaded += 1
                #close the popup
                driver.find_element(By.XPATH, "//button[text()='×']").click()
                WebDriverWait(driver, 10).until(
                    EC.invisibility_of_element_located((By.XPATH, "//div[contains(@class,'view-signin-modal') and contains(@class,'in')]"))
                )
            except Exception as e:
                log_fn(f"Error processing row: {e}")
                log_fn("Likely there is no sign out photo for 1 of the days. If so ignore this error.")

        if progress_fn:
            progress_fn(month_idx + 1, total_months)

    log_fn(f"Check-in/out download complete. {photos_downloaded} photos downloaded.")


# Runs in the logged-in page: fetches a portal page and pulls out what we need as plain data.
_FETCH_JS = """
const [url, extract, done] = arguments;
fetch(url, {credentials: 'same-origin'}).then(async r => {
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
  if (doc.querySelector('input[name=password]')) throw new Error('the portal logged out');
  const text = e => e ? e.textContent.trim().replace(/\\s+/g, ' ') : '';
  const abs = h => new URL(h, r.url).href;
  done({ok: new Function('doc', 'text', 'abs', extract)(doc, text, abs)});
}).catch(e => done({error: String(e)}));
"""

_POSTS_JS = """
return [...doc.querySelectorAll('div.infinite-item.post')].map(p => {
  const title = p.querySelector('.post-title');
  const next = title && title.closest('p') && title.closest('p').nextElementSibling;
  return {
    id: p.dataset.rid, date: text(p.querySelector('p.text-muted')), title: text(title),
    description: next && next.tagName === 'P' ? text(next) : '',
    media: [...p.querySelectorAll('.whole-album a.bi-gallery-item')].map(a => abs(a.getAttribute('href'))),
    links: [...new Set([...p.querySelectorAll('a[href^="http"]')]
      .filter(a => !a.classList.contains('bi-gallery-item')).map(a => a.href))],
  };
});
"""

_ANNOUNCEMENTS_JS = """
return [...doc.querySelectorAll('tr')].map(tr => [tr, tr.querySelector('a[href*="func=view&id="]')])
  .filter(([, a]) => a)
  .map(([tr, a]) => ({date: text(tr.querySelector('td')), title: text(a), url: abs(a.getAttribute('href'))}));
"""

_ATTACHMENTS_JS = """
return [...new Set([...doc.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))
  .filter(h => /func=download_attachment/.test(h) || /\\.pdf(\\?|$)/i.test(h)).map(abs))];
"""


def _read(driver, url, extract):
    driver.set_script_timeout(60)
    result = driver.execute_async_script(_FETCH_JS, url, extract)
    if "error" in result:
        raise RuntimeError(f"Could not read a portal page: {result['error']}")
    return result["ok"]


def _short(title):
    return sanitize_filename(title).strip().replace("  ", " ").replace(" ", "_")[:30].rstrip(". ") or "untitled"


def full_size_url(url):
    """Photo links point to a reduced copy (.tn.NAME.JPG.big.jpg); return the original's link (NAME.JPG)."""
    return re.sub(r"/\.tn\.([^/]+)\.big\.jpg$", r"/\1", url)


def download_activities(driver, config, activities_dir, log_fn=None, progress_fn=None, cancel_event=None):
    """Download the photos and videos in the year's class posts, and list their links in links.txt."""
    log_fn = log_fn or _default_log
    year = int(config["signin_year_to_download"])

    driver.get(config["page_activities"])
    _sleep(config)
    # each school year is a separate class; look in all of them and keep posts from the chosen year
    hrefs = driver.execute_script("return [...document.querySelectorAll('a[href*=\"gid=\"]')].map(a => a.href)")
    classes = list(dict.fromkeys(re.findall(r"[?&]gid=(\d+)", " ".join([driver.current_url, *hrefs]))))
    posts = {}
    for gid in classes:
        page = 1
        while not (cancel_event and cancel_event.is_set()):
            found = _read(driver, f"{config['page_activities']}&func=get_wall_posts&gid={gid}&pg={page}&size=wide", _POSTS_JS)
            new = [p for p in found if p["id"] not in posts]
            if not new:
                break
            for p in new:
                p["when"] = parser.parse(p["date"])
                posts[p["id"]] = p
            page += 1
    posts = [p for p in posts.values() if p["when"].year == year]
    log_fn(f"Found {len(posts)} class posts in {year}.")

    session = _session(driver)
    used, links, saved, failed = set(), [], 0, 0
    for i, p in enumerate(posts):
        base = p["when"].strftime("%Y-%m-%d_%H%M%S") + "_" + _short(p["title"])
        if base in used:
            base += "_" + p["id"]
        used.add(base)
        links += [f"{p['when']:%Y-%m-%d}\t{p['title']}\t{link}" for link in p["links"]]
        for n, url in enumerate(p["media"], 1):
            if cancel_event and cancel_event.is_set():
                return
            # the original first, then the reduced copy if there is no original
            for candidate in dict.fromkeys((full_size_url(url), url)):
                ext = os.path.splitext(urlparse(candidate).path)[1].lower()
                ext = ext if re.fullmatch(r"\.\w{1,5}", ext) else ".jpg"
                path = os.path.join(activities_dir, f"{base}_{n:03}{ext}")
                try:
                    _fetch(session, candidate, path)
                except Exception as e:
                    error = e
                    continue
                _stamp(path, p["when"], f"{p['title']}: {p['description']}", log_fn)
                log_fn("Downloaded " + path)
                saved += 1
                break
            else:
                failed += 1
                log_fn(f"Failed: item {n} of '{p['title']}' ({p['date']}): {error}")
        if progress_fn:
            progress_fn(i + 1, len(posts))

    if links:
        path = os.path.join(activities_dir, "links.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(links) + "\n")
        log_fn(f"Saved {len(links)} links from posts (e.g. YouTube) to {path}")
    log_fn(f"Activities complete. {saved} photos and videos downloaded, {failed} failed.")


def _attachment_name(response_headers, url, number):
    # quoted names may contain ";", as in "Tom &amp; Notes.pdf"
    match = re.search(r'filename=(?:"([^"]+)"|([^;]+))', response_headers.get("Content-Disposition", ""))
    name = (match[1] or match[2]) if match else unquote(os.path.basename(urlparse(url).path))
    try:
        name = name.encode("latin-1").decode("utf-8")  # headers arrive as latin-1
    except UnicodeError:
        pass
    return sanitize_filename(html.unescape(name))[-120:] or f"attachment_{number}"


def download_attachments(driver, config, announcements_dir, log_fn=None, progress_fn=None, cancel_event=None):
    """Download files attached to the year's announcements. Opening them marks them as read on the portal."""
    log_fn = log_fn or _default_log
    year = int(config["signin_year_to_download"])
    page = config.get("page_announcements") or config["page_activities"].replace("/classspace", "/announce")
    driver.get(page)
    _sleep(config)
    items = [(parser.parse(a["date"], dayfirst=True), a) for a in _read(driver, page, _ANNOUNCEMENTS_JS)]
    items = [(when, a) for when, a in items if when.year == year]
    log_fn(f"Found {len(items)} announcements in {year}.")

    host = urlparse(config["page_login"]).netloc
    session = _session(driver)
    saved = failed = 0
    for i, (when, a) in enumerate(items):
        for n, url in enumerate(_read(driver, a["url"], _ATTACHMENTS_JS), 1):
            if cancel_event and cancel_event.is_set():
                return
            if urlparse(url).netloc != host:
                continue
            url = url.replace("http://", urlparse(config["page_login"]).scheme + "://", 1)
            part = os.path.join(announcements_dir, "download.tmp")
            try:
                name = _attachment_name(_fetch(session, url, part), url, n)
                path = os.path.join(announcements_dir, f"{when:%Y-%m-%d}_{_short(a['title'])}_{n}_{name}")
                os.replace(part, path)
                os.utime(path, (when.timestamp(),) * 2)
                log_fn("Downloaded " + path)
                saved += 1
            except Exception as e:
                failed += 1
                log_fn(f"Failed: attachment {n} of '{a['title']}': {e}")
        if progress_fn:
            progress_fn(i + 1, len(items))
    log_fn(f"Announcements complete. {saved} attachments downloaded, {failed} failed.")


def run_downloads(driver, config, base_dir=None, log_fn=None, progress_fn=None, cancel_event=None):
    """Log in, then download everything chosen for each child in childname (comma-separated)."""
    log_fn = log_fn or _default_log
    children = [c.strip() for c in config["childname"].split(",") if c.strip()]
    steps = (
        ("download_checkin", "Check-in", 0, download_checkin_photos),
        ("download_activities", "Activities", 1, download_activities),
        ("download_attachments", "Announcements", 2, download_attachments),
    )
    do_login(driver, config, log_fn)
    menu = child_menu(driver)
    if menu is None and len(children) > 1:
        raise ValueError("This account shows only one child. Enter one name.")
    for child in children if menu else []:
        match_child([name for name, _ in menu], child)  # catch a wrong name before downloading anything

    for i, child in enumerate(children):
        if cancel_event and cancel_event.is_set():
            return
        if i:
            driver.execute_script("document.getElementById('backtoparent').click()")
        log_fn(f"=== {child} ===")
        select_child(driver, child, log_fn)
        child_config = {**config, "childname": child}
        dirs = setup_directories(child_config, base_dir)
        for key, label, d, step in steps:
            if config.get(key, "no") == "yes" and not (cancel_event and cancel_event.is_set()):
                log_fn(f"--- {label} ---")
                report = progress_fn and (lambda c, t, label=label: progress_fn(c, t, f"[{label}]"))
                step(driver, child_config, dirs[d], log_fn, report, cancel_event)


def run_cli():
    """Full CLI workflow."""
    driver = create_driver()
    try:
        run_downloads(driver, load_config('config.properties'))
    finally:
        driver.quit()
        os.system('pause')


if __name__ == "__main__":
    run_cli()
