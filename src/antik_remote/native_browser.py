"""Control installed Safari and Firefox using their native WebDriver implementations."""
import asyncio
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    ElementNotInteractableException,
    InvalidSessionIdException,
    NoSuchWindowException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By

from antik_remote.browser_choice import BrowserSetupError

AUDIO_SCRIPT = Path(__file__).with_name("player_audio.js").read_text()
PLAY_BUTTON = '.plyr [data-plyr="play"]:not([aria-pressed="true"]), .player [aria-label="Prehrať"]'


def start_driver(browser: str, profile: Path | None = None):
    try:
        if browser == "safari":
            driver = webdriver.Safari(service=webdriver.SafariService(executable_path="/usr/bin/safaridriver"))
        else:
            options = webdriver.FirefoxOptions()
            if profile is not None:
                profile.mkdir(mode=0o700, parents=True, exist_ok=True)
                options.add_argument("-profile")
                options.add_argument(str(profile.resolve()))
            driver = webdriver.Firefox(options=options)
    except (OSError, WebDriverException) as exc:
        message = ("Safari could not start. Enable Safari WebDriver with 'safaridriver --enable' "
                   "and check that no other Safari automation session is open."
                   if browser == "safari" else "Firefox could not start. Check Firefox and geckodriver.")
        raise BrowserSetupError(message) from exc
    try:
        driver.set_page_load_timeout(15)
        driver.set_script_timeout(3)
    except WebDriverException:
        driver.quit()
        raise
    return driver


class NativeTab:
    def __init__(self, driver):
        self.driver = driver
        self.closed = False

    def is_closed(self):
        return self.closed

    async def run(self, fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except (InvalidSessionIdException, NoSuchWindowException):
            self.closed = True
            raise

    async def navigate(self, url):
        try:
            await self.run(self.driver.get, url)
        except TimeoutException:
            pass  # The guide can continue to mount after load times out.

    async def evaluate(self, expression, *args):
        # Safari does not expose a preload hook. Install the helper once per
        # ANTIK document, including after manual navigation.
        script = AUDIO_SCRIPT + "\nreturn (" + expression + ")(...arguments);"
        return await self.run(self.driver.execute_script, script, *args)

    async def click_visible(self, selector, *, reveal_controls=False):
        def click():
            if reveal_controls:
                for video in self.driver.find_elements(By.CSS_SELECTOR, ".plyr video"):
                    if video.is_displayed():
                        ActionChains(self.driver).move_to_element(video).perform()
                        break
            for button in self.driver.find_elements(By.CSS_SELECTOR, selector):
                if button.is_displayed():
                    button.click()
                    return True
            return False
        try:
            return await self.run(click)
        except (ElementClickInterceptedException, ElementNotInteractableException,
                StaleElementReferenceException):
            return False

    async def close(self):
        try:
            await asyncio.to_thread(self.driver.quit)
        finally:
            self.closed = True

    async def stop(self):
        if not self.closed:
            try:
                await self.run(self.driver.close)
            except (InvalidSessionIdException, NoSuchWindowException):
                pass
        await self.close()
