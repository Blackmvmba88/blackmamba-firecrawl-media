use framework "Foundation"
use scripting additions

on run argv
    set scriptURL to current application's NSURL's fileURLWithPath:(item 1 of argv)
    set jsSource to (current application's NSString's stringWithContentsOfURL:scriptURL encoding:4 |error|:(missing value)) as text
    tell application "Safari"
        repeat with w in windows
            repeat with t in tabs of w
                set address to URL of t
                if address is not missing value and (address starts with "https://suno.com/studio" or address starts with "https://www.suno.com/studio") then
                    return do JavaScript jsSource in t
                end if
            end repeat
        end repeat
    end tell
    error "No hay una pestaña de Suno Studio abierta."
end run
