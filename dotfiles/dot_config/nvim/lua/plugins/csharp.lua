return {
  -- 1. Ensure the extended plugin is installed
  {
    "Hoffs/omnisharp-extended-lsp.nvim",
    ft = "cs",
  },

  -- 2. Use a direct Neovim configuration block to force capability injection
  {
    "AstroNvim/astrolsp",
    opts = function(_, opts)
      -- Create an Autocommand that runs the microsecond an LSP attaches to a buffer
      vim.api.nvim_create_autocmd("LspAttach", {
        group = vim.api.nvim_create_augroup("OmnisharpForceCapabilities", { clear = true }),
        callback = function(args)
          local client = vim.lsp.get_client_by_id(args.data.client_id)
          if client and client.name == "omnisharp" then
            -- Inject the fake capabilities directly into the running instance runtime
            client.server_capabilities.implementationProvider = true
            client.server_capabilities.definitionProvider = true

            -- Directly override the keymaps right inside this buffer instance
            vim.keymap.set("n", "gri", function()
              require("omnisharp_extended").lsp_implementation()
            end, { buffer = args.buf, desc = "Go to C# implementation" })

            vim.keymap.set("n", "gd", function()
              require("omnisharp_extended").lsp_definition()
            end, { buffer = args.buf, desc = "Go to C# definition" })
          end
        end,
      })

      -- Return original options unchanged
      return opts
    end,
  },
}

