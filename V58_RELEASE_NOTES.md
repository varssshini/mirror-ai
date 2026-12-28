# Mirror AI V58 - zoom keeps the spot you are looking at

Page viewer only, the same for every language. Translation, layout and files are not touched.

- Cause: zooming changed the size of the page but not the scroll position, so the page grew from its top left corner.
- Now the point under the mouse pointer (Ctrl + wheel, touchpad or touch-screen pinch) or the middle of the page
  (buttons, keys) stays where it is, in both pages of the side-by-side view.
- The same holds for full screen, hiding the text panel, changing the view and resizing the window.
- New: Ctrl + plus / minus / 0 zoom the page instead of the browser window while the viewer is open and nothing is being
  typed; "Fit page"; a zoom label. In a narrow window the zoom buttons wrap.
- Zoom stays between 50 % and 400 %. "Fit page" may go lower when the page would not fit otherwise.
- Zooming asks nothing of the server.

## Tests
- tests/test_v58_zoom.py: the real app in headless Edge or Chrome, with real wheel, key and touch input.

## Limits
- At the edge of a page the spot has to move, because there is nothing left to scroll.
- Two-finger zoom was tested with simulated touches, not on a real touch screen.
