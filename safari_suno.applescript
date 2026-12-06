tell application "Safari"
    repeat with w in windows
        repeat with t in tabs of w
            set address to URL of t
            if address starts with "https://suno.com/studio" or address starts with "https://www.suno.com/studio" then
                set current tab of w to t
                set index of w to 1
                activate
                return
            end if
        end repeat
    end repeat
    open location "https://suno.com/studio"
    activate
end tell
