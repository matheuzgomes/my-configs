return {
  {
    "neovim/nvim-lspconfig",
    opts = function(_, opts)
      opts.servers.pyright = opts.servers.pyright or {}
      opts.servers.pyright.enabled = false

      opts.servers.basedpyright = opts.servers.basedpyright or {}
      opts.servers.basedpyright.enabled = false

      opts.servers.pyrefly = opts.servers.pyrefly or {}
      opts.servers.pyrefly.enabled = true
    end,
  },
  {
    "mason-org/mason.nvim",
    opts = {
      ensure_installed = { "pyrefly" },
    },
  },
}
