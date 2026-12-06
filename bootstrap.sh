#!/usr/bin/env bash
set -e

echo "=== my-configs bootstrap ==="

# Detect OS
if [[ "$OSTYPE" == "darwin"* ]]; then
  OS="macos"
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
  OS="linux"
else
  echo "OS não suportado: $OSTYPE"
  exit 1
fi
echo "→ SO detectado: $OS"

# ── GNU Stow ──────────────────────────────────
if ! command -v stow &>/dev/null; then
  echo "→ Instalando stow..."
  if [[ "$OS" == "macos" ]]; then
    brew install stow
  else
    sudo apt-get install -y stow
  fi
fi

# ── Deps ───────────────────────────────────────
install_deps() {
  if [[ "$OS" == "macos" ]]; then
    # Homebrew
    if ! command -v brew &>/dev/null; then
      echo "→ Instalando Homebrew..."
      /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    fi
    brew install neovim herdr git ripgrep fd fzf stow lazygit jq
  else
    # Ubuntu/Debian
    sudo apt-get update
    sudo apt-get install -y git ripgrep fd-find fzf stow jq

    # fd no Ubuntu chama fdfind, cria alias
    if ! command -v fd &>/dev/null && command -v fdfind &>/dev/null; then
      mkdir -p ~/.local/bin
      ln -sf "$(which fdfind)" ~/.local/bin/fd
    fi

    # herdr: instala via script oficial (não está no apt)
    if ! command -v herdr &>/dev/null; then
      curl -fsSL https://herdr.dev/install.sh | sh
    fi

    # neovim: apt traz versão velha demais pro LazyVim (>= 0.11.2), instala o tarball oficial no /opt
    NVIM_MIN="0.11.2"
    NVIM_CUR=$(nvim --version 2>/dev/null | head -1 | sed -n 's/.*v\([0-9][0-9.]*\).*/\1/p')
    if ! command -v nvim &>/dev/null || ! printf '%s\n' "$NVIM_MIN" "$NVIM_CUR" | sort -V -C; then
      echo "→ Instalando Neovim ($NVIM_MIN+) no /opt..."
      case "$(uname -m)" in
        aarch64 | arm64) NVIM_ARCH="arm64" ;;
        *) NVIM_ARCH="x86_64" ;;
      esac
      curl -fsSLo /tmp/nvim.tar.gz "https://github.com/neovim/neovim/releases/latest/download/nvim-linux-${NVIM_ARCH}.tar.gz"
      sudo rm -rf "/opt/nvim-linux-${NVIM_ARCH}"
      sudo tar -C /opt -xzf /tmp/nvim.tar.gz
      sudo ln -sf "/opt/nvim-linux-${NVIM_ARCH}/bin/nvim" /usr/local/bin/nvim
      rm -f /tmp/nvim.tar.gz
    fi

    # lazygit: não está no apt (PPA deprecated), usa o método oficial do README do lazygit
    if ! command -v lazygit &>/dev/null; then
      echo "→ Instalando lazygit..."
      LAZYGIT_VERSION=$(curl -fsSL https://api.github.com/repos/jesseduffield/lazygit/releases/latest | grep -Po '"tag_name": *"v\K[^"]*')
      LAZYGIT_ARCH=$(uname -m | sed -e 's/aarch64/arm64/')
      curl -fsSLo /tmp/lazygit.tar.gz "https://github.com/jesseduffield/lazygit/releases/download/v${LAZYGIT_VERSION}/lazygit_${LAZYGIT_VERSION}_Linux_${LAZYGIT_ARCH}.tar.gz"
      tar xzf /tmp/lazygit.tar.gz -C /tmp lazygit
      sudo install /tmp/lazygit -D -t /usr/local/bin/
      rm -f /tmp/lazygit.tar.gz
    fi
  fi
}

echo -n "→ Instalar dependências? (nvim, herdr, rg, fd, fzf, lazygit, jq) [S/n] "
read -r answer
if [[ "$answer" != "n" ]] && [[ "$answer" != "N" ]]; then
  install_deps
fi

# ── Stow symlinks ──────────────────────────────
cd "$(dirname "$0")"

echo "→ Criando symlinks..."
stow nvim   && echo "   ✓ nvim"
stow --no-folding herdr && echo "   ✓ herdr"

# ── Claude Code ────────────────────────────────
echo -n "→ Configurar Claude Code (ai-memory, ~/.claude)? [S/n] "
read -r answer_claude
if [[ "$answer_claude" != "n" ]] && [[ "$answer_claude" != "N" ]]; then
  # ai-memory antes do stow: `ai-memory setup` escreve os hooks em settings.json,
  # e o merge-settings.sh (último passo) substitui esses hooks pelos do base.
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v ai-memory &>/dev/null; then
    echo "→ Instalando ai-memory..."
    curl -fsSL https://github.com/akitaonrails/ai-memory/releases/latest/download/install.sh | sh
  fi
  if ! ai-memory setup --agent claude-code; then
    echo "   ⚠ ai-memory setup não concluído; rode depois: ai-memory setup --agent claude-code" >&2
  fi

  if ! stow --no-folding claude; then
    echo "   ✗ stow claude falhou: arquivos já existem em ~/.claude. Veja \"Migração\" no README (stow --adopt)." >&2
    exit 1
  fi
  echo "   ✓ claude"
  # Plugins: link da pasta inteira (fora do stow), para arquivo novo entrar sem re-stow.
  # O Claude Code carrega como plugin (<nome>@skills-dir) a pasta de ~/.claude/skills com .claude-plugin/.
  for plugin in harmless quality-gates; do
    link="$HOME/.claude/skills/$plugin"
    if [[ -e "$link" && ! -L "$link" ]]; then
      echo "   ✗ $link já existe e não é symlink; remova e rode de novo." >&2
      exit 1
    fi
    ln -sfn "$PWD/plugins/$plugin" "$link"
    echo "   ✓ $plugin"
  done
  if ! stow --no-folding agents; then
    echo "   ✗ stow agents falhou: ~/.agents/.skill-lock.json já existe como arquivo. Veja \"Migração\" no README (stow --adopt)." >&2
    exit 1
  fi
  echo "   ✓ agents"
  if [[ "$OS" == "linux" ]]; then
    if ! stow --no-folding ai-memory; then
      echo "   ✗ stow ai-memory falhou: arquivos já existem em ~/.config/systemd/user. Veja \"Migração\" no README (stow --adopt)." >&2
      exit 1
    fi
    echo "   ✓ ai-memory"
    systemctl --user daemon-reload
  fi

  echo -n "→ Reinstalar as skills do lock (npx skills)? [S/n] "
  read -r answer_skills
  if [[ "$answer_skills" != "n" ]] && [[ "$answer_skills" != "N" ]]; then
    if ! ./claude-settings/restore-skills.sh; then
      echo "   ⚠ restore-skills falhou; rode de novo: ./claude-settings/restore-skills.sh" >&2
    fi
  fi

  ./claude-settings/merge-settings.sh
fi

# ── Windows Terminal theme (só dentro do WSL) ──
# Copia (não symlink): DrvFs sem Modo de Desenvolvedor não cria links
# simbólicos que apps nativos do Windows conseguem seguir.
#if [[ -d /mnt/c/Users ]]; then
# WT_DIR=$(compgen -G "/mnt/c/Users/*/AppData/Local/Packages/Microsoft.WindowsTerminal_8wekyb3d8bbwe/LocalState" | head -1)
#  if [[ -n "$WT_DIR" ]]; then
#    cp windows-terminal/settings.json "$WT_DIR/settings.json" && echo "   ✓ windows-terminal"
#  fi
#fi

echo ""
echo "=== Pronto! ==="
echo "Abra o nvim e deixe o Lazy instalar os plugins."
