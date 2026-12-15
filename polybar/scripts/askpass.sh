#!/bin/bash
# SUDO_ASKPASS for clicks from polybar, where sudo has no terminal to ask on.
zenity --password --title="sudo" 2>/dev/null
