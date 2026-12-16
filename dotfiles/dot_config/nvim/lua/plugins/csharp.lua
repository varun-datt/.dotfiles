return {
  { "seblyng/roslyn.nvim", ft = "cs", opts = {} },
  {
    "WhoIsSethDaniel/mason-tool-installer.nvim",
    optional = true,
    opts = function(_, opts)
      opts.ensure_installed =
        require("astrocore").list_insert_unique(opts.ensure_installed, { "roslyn-language-server" })
    end,
  },
  {
    "AstroNvim/astrocore",
    optional = true,
    opts = { treesitter = { ensure_installed = { "c_sharp" } } },
  },
}
