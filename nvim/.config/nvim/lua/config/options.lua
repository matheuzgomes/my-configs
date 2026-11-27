vim.g.ai_cmp = true
vim.opt.clipboard = "unnamedplus"
vim.opt.ttimeoutlen = 10

-- WSL: win32yank/clip.exe hang on a locked Windows clipboard and freeze Neovim
-- on every yank (`unnamedplus` + yanky sync). OSC 52 writes to the terminal
-- instead of spawning a Windows process. Paste from Windows with Ctrl+Shift+V.
local osc52 = require("vim.ui.clipboard.osc52")
local function paste()
  return { vim.split(vim.fn.getreg('"'), "\n"), vim.fn.getregtype('"') }
end
vim.g.clipboard = {
  name = "osc52-copy",
  copy = {
    ["+"] = osc52.copy("+"),
    ["*"] = osc52.copy("*"),
  },
  paste = {
    ["+"] = paste,
    ["*"] = paste,
  },
}
