#!/bin/bash

sudo apt update

sudo apt install -y \
    i3 \
    curl \
    zsh \
    feh \
    git \
    rxvt-unicode \
    htop \
    polybar \
    picom \
    rofi \
    tmux \
    fonts-font-awesome \
    zsh-autosuggestions \
    zsh-syntax-highlighting \
    thunar \
    arandr \
    lxappearance \
    vim \
    bat \
    autojump \
    xfce4-clipman \
    xfce4-screenshooter \
    xclip \
    x11vnc \
    wireguard \
    wireguard-tools \
    vagrant \
    tigervnc-viewer \
    samba \
    samba-vfs-modules \
    rxvt-unicode \
    git \
    remmina \
    psensor \
    zenity \
    zip \
    suckless-tools \
    hwinfo \
    htop \
    fonts-noto-color-emoji \
    fonts-noto-core \
    flatpak \
    evince \
    blueman \
    bluez \
    awscli \
    pavucontrol

sudo chsh efazati -s /bin/zsh

mkdir -p $HOME/.fonts/
# Monaco is in dots-private (not ours to publish); dots-doctor installs it
# Vazirmatn NL carries Persian only, no Latin. fontconfig/conf.d/99-persian.conf
# puts it at the head of every generic family so Persian stops falling on
# DejaVu's poor Arabic glyphs while Latin keeps coming from DejaVu.
cp ./fonts/Vazirmatn-NL-*.ttf $HOME/.fonts/
fc-cache -fv

OH_ZSH_PATH="$HOME/.oh-my-zsh"
ZSH= sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)"

# Config folder
ln -s $(realpath ./i3) $HOME/.config/
ln -s $(realpath ./polybar) $HOME/.config/
# polybar draws Persian as loose letters in the wrong order; scripts/title.py
# shapes it with these. Without them the title falls back to raw text (arch,
# 16 Dec 2026). Arch refuses a user pip without --break-system-packages, and
# Ubuntu 22.04's pip 22 does not know that option, hence the fallback.
pip3 install --user --break-system-packages arabic-reshaper python-bidi 2>/dev/null \
  || pip3 install --user arabic-reshaper python-bidi
ln -s $(realpath ./rofi) $HOME/.config/
ln -s $(realpath ./dunst) $HOME/.config/
ln -s $(realpath ./picom) $HOME/.config/
mkdir -p $HOME/bin && ln -sf $(realpath ./bin/vlc-overlay) $HOME/bin/
# Link the conf file, not the dir: ~/.config/fontconfig usually already exists
# as a real directory, and then linking the dir silently does nothing.
mkdir -p $HOME/.config/fontconfig/conf.d
ln -sf $(realpath ./fontconfig/conf.d/99-persian.conf) $HOME/.config/fontconfig/conf.d/
fc-cache -f

# Warp terminal — symlink config FILES only (never the whole dir: it also holds
# warp.sqlite state + user_preferences.json which must stay local, not in git).
mkdir -p $HOME/.config/warp-terminal
ln -sfn $(realpath ./warp/settings.toml)    $HOME/.config/warp-terminal/settings.toml
ln -sfn $(realpath ./warp/keybindings.yaml) $HOME/.config/warp-terminal/keybindings.yaml
ln -sfn $(realpath ./warp/themes)           $HOME/.config/warp-terminal/themes

rm -rf $HOME/.urxvt
ln -s $(realpath ./urxvt) $HOME/.urxvt
rm -rf $HOME/.tmux
ln -s $(realpath ./tmux) $HOME/.tmux
rm -rf $HOME/images
ln -s $(realpath ./images) $HOME/images

ln -s $(realpath ./Xdefaults) $HOME/.Xdefaults
ln -s $(realpath ./Xresources) $HOME/.Xresources

# Dark GTK theme. i3 runs no settings daemon, so settings.ini alone is not
# reliably honoured (Thunar stayed light). GTK_THEME forces it: xprofile for
# the X session (lightdm sources it), environment.d for dbus/systemd-activated
# apps. Relogin to apply; `thunar -q` first, it reuses a running process.
ln -sfn $(realpath ./xprofile) $HOME/.xprofile
mkdir -p $HOME/.config/environment.d
ln -sfn $(realpath ./environment.d/gtk-theme.conf) $HOME/.config/environment.d/gtk-theme.conf
gsettings set org.gnome.desktop.interface gtk-theme 'Adwaita-dark'
ln -s $(realpath ./vimrc) $HOME/.vimrc
ln -s $(realpath ./tmux.conf) $HOME/.tmux.conf

rm -rf $HOME/.zshrc
ln -s $(realpath ./zshrc) $HOME/.zshrc

mkdir -p $HOME/bin/screen
ln -s /home/efazati/.screenlayout/1mon.sh $HOME/bin/screen/default.sh

ln -sfn $(realpath ./bin/warp-scratch.sh) $HOME/bin/warp-scratch.sh
ln -sfn $(realpath ./bin/thunar-scratch.sh) $HOME/bin/thunar-scratch.sh
# Ghostty: config dir, the term wrapper i3 and rofi call, and the folder
# opener that makes folder links in the prompt and ls cd (see zshrc.ghostty).
# Ghostty itself: sudo pacman -S ghostty (or its .deb on Debian).
ln -sfn $(realpath ./ghostty) $HOME/.config/ghostty
ln -sfn $(realpath ./bin/term) $HOME/bin/term
ln -sfn $(realpath ./bin/term-link) $HOME/bin/term-link
ln -sfn $(realpath ./bin/bidi-pty) $HOME/bin/bidi-pty
mkdir -p $HOME/.local/share/applications
sed "s|^Exec=term-link|Exec=$HOME/bin/term-link|" ./ghostty/term-link.desktop > $HOME/.local/share/applications/term-link.desktop
xdg-mime default term-link.desktop inode/directory
# Thunar restoring its own size/position fights the scratchpad centering.
xfconf-query -c thunar -p /misc-remember-geometry -n -t bool -s false


sudo chmod a+rw $OH_ZSH_PATH

git clone https://github.com/zsh-users/zsh-autosuggestions.git $OH_ZSH_PATH/plugins/zsh-autosuggestions
git clone https://github.com/zsh-users/zsh-syntax-highlighting.git $OH_ZSH_PATH/plugins/zsh-syntax-highlighting
git clone https://github.com/zdharma-continuum/fast-syntax-highlighting.git ${OH_ZSH_PATH:-$HOME/.oh-my-zsh/custom}/plugins/fast-syntax-highlighting
git clone --depth 1 -- https://github.com/marlonrichert/zsh-autocomplete.git $OH_ZSH_PATH/plugins/zsh-autocomplete

chmod 755 $HOME/.oh-my-zsh/plugins/*

sudo chmod 777 /etc/wireguard

# INSERT_YOUR_USERNAME ALL = (root) NOPASSWD: /usr/bin/wg-quick
# /etc/sudoers.d/wiregaurd

# sudo ln -s /opt/Synergy/synergy /usr/local/bin

mkdir -p ~/.vim/pack/plugins/start && git clone https://github.com/mg979/vim-visual-multi ~/.vim/pack/plugins/start/vim-visual-multi

git clone --depth=1 https://github.com/tfutils/tfenv.git $HOME/.tfenv

### 1Password
sudo -s \
curl -sS https://downloads.1password.com/linux/keys/1password.asc | \
gpg --dearmor --output /usr/share/keyrings/1password-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/1password-archive-keyring.gpg] https://downloads.1password.com/linux/debian/$(dpkg --print-architecture) stable main" |
tee /etc/apt/sources.list.d/1password.list
mkdir -p /etc/debsig/policies/AC2D62742012EA22/
curl -sS https://downloads.1password.com/linux/debian/debsig/1password.pol | \
tee /etc/debsig/policies/AC2D62742012EA22/1password.pol
mkdir -p /usr/share/debsig/keyrings/AC2D62742012EA22
curl -sS https://downloads.1password.com/linux/keys/1password.asc | \
gpg --dearmor --output /usr/share/debsig/keyrings/AC2D62742012EA22/debsig.gpg
apt update && apt install 1password-cli


### Docker
sh -c "$(curl -fsSL https://get.docker.com )"

### VSCode / Cursor — link our config into whichever editors are present
for ed in Code Cursor; do
  d="$HOME/.config/$ed/User"
  mkdir -p "$d"
  ln -sfn "$(realpath vscode/settings.json)"    "$d/settings.json"
  ln -sfn "$(realpath vscode/keybindings.json)" "$d/keybindings.json"
done
ln -s $(realpath ./gromit-mpx.cfg) ~/.config/gromit-mpx.cfg

# What this script missed or a later change added: dots-doctor checks it
# at every i3 start, and fixes what needs no root.
./bin/dots-doctor
