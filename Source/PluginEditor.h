#pragma once

#include <JuceHeader.h>
#include "PluginProcessor.h"

class VstAiDemoAudioProcessorEditor final : public juce::AudioProcessorEditor
{
public:
    explicit VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor&);
    ~VstAiDemoAudioProcessorEditor() override = default;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    VstAiDemoAudioProcessor& processorRef;

    // ---- Delay controls ----
    juce::Slider delayTimeKnob;
    juce::Slider delayFeedbackKnob;
    juce::Slider delayMixKnob;
    juce::Label  delayTimeLabel;
    juce::Label  delayFeedbackLabel;
    juce::Label  delayMixLabel;

    // ---- Reverb controls ----
    juce::Slider reverbSizeKnob;
    juce::Slider reverbDampingKnob;
    juce::Slider reverbMixKnob;
    juce::Label  reverbSizeLabel;
    juce::Label  reverbDampingLabel;
    juce::Label  reverbMixLabel;

    // ---- Section labels ----
    juce::Label delayGroupLabel;
    juce::Label reverbGroupLabel;

    // ---- Attachments ----
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayTimeAttach;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayFeedbackAttach;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> delayMixAttach;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbSizeAttach;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbDampingAttach;
    std::unique_ptr<juce::AudioProcessorValueTreeState::SliderAttachment> reverbMixAttach;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(VstAiDemoAudioProcessorEditor)
};
