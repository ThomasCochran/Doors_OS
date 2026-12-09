Real Flatpak bundles of the tiny `org.gtk.Gtk3theme.Adwaita-dark//3.22` runtime,
made with:

    flatpak build-bundle --runtime --repo-url=https://dl.flathub.org/repo/ \
        [--gpg-keys=flathub.gpg] REPO OUT.flatpak org.gtk.Gtk3theme.Adwaita-dark 3.22

from a private installation. `-signed` embeds Flathub's public GPG key; `-unsigned` doesn't.

`porch-test-app.flatpak` is a tiny real *app* (`io.github.darktardigrade.PorchTestApp`,
a shell script + desktop file + icon + metainfo, permissions: network, Downloads,
Wayland), built with `flatpak build-init/build-finish/build-export/build-bundle`.
Its runtime is the theme runtime above and it carries a `RuntimeRepo` pointing at
Flathub, so installing it asks to add Flathub. It has no embedded AppStream.
