function faster_reference(faster, source, target)
% FASTER's answer to a recording, for tests/test_clean.py (FasterReferenceTests): GIOVA must give the same numbers.
%
% Uses the authors' own functions (Nolan, Whelan, Reilly; GPL), which are not part of GIOVA: FASTER.zip from
% https://sourceforge.net/projects/faster, unpacked into the folder `faster`. Needs MATLAB with the Signal Processing
% and Statistics toolboxes; EEGLAB is not needed. From GIOVA's folder:
%
%     .venv/Scripts/python tests/test_clean.py --write-faster recording.mat
%     matlab -batch "addpath tools; faster_reference('<faster>', 'recording.mat', 'tests/data/faster_reference.json')"
helpers = tempname; mkdir(helpers);
% EEGLAB's kurt, which FASTER calls; a z-score does not see its scale or offset
f = fopen(fullfile(helpers, 'kurt.m'), 'w'); fprintf(f, 'function k = kurt(x)\nk = kurtosis(x) - 3;\n'); fclose(f);
addpath(faster, helpers);
given = load(source); n = size(given.x, 1); names = cellstr(given.names);
[turn, up] = cart2sph(given.places(:, 1), given.places(:, 2), given.places(:, 3));
for k = 1:n
    where(k) = struct('theta', -rad2deg(turn(k)), 'radius', 0.5 - rad2deg(up(k)) / 180, ...
                      'X', given.places(k, 1), 'Y', given.places(k, 2), 'Z', given.places(k, 3)); %#ok<AGROW>
end
fs = double(given.fs); reference = find(strcmp(names, given.reference));
EEG = struct('data', given.x, 'chanlocs', where, 'nbchan', n, 'srate', fs);
channels = channel_properties(EEG, 1:n, reference);
out.channels = zscore(channels); out.bad_channels = row(setdiff(find(min_z(channels)), reference));
C = EEG; C.icaact = given.sources; C.icawinv = given.maps; C.icaweights = 1;
[~, eog] = ismember(cellstr(given.eog), names);
components = component_properties(C, eog(:)', [90 100]);
out.components = zscore(components); out.bad_components = row(find(min_z(components)));
T = EEG; T.data = reshape(given.x, n, fs, []);
trials = epoch_properties(T, 1:n);
out.trials = zscore(trials); out.bad_trials = row(find(min_z(trials)));
out.bad_inside = zeros(0, 2);
for k = 1:size(T.data, 3)
    inside = single_epoch_channel_properties(T, k, 1:n); bad = find(min_z(inside));
    out.bad_inside = [out.bad_inside; repmat(k - 1, numel(bad), 1), bad - 1];
    if k == 11, out.inside_trial_11 = zscore(inside); end
end
f = fopen(target, 'w'); fprintf(f, '%s\n', jsonencode(out)); fclose(f);
rmpath(helpers); rmdir(helpers, 's');
end

function out = row(found)
% rows counted from 0, always a list in JSON
out = num2cell(found(:)' - 1);
end
